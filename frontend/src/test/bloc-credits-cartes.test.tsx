/**
 * `BlocCredits`, le bloc Charges d'emprunt.
 *
 * Dans cet ordre : les deux totaux (passif total, total des mensualités), la
 * liste des crédits (une ligne par crédit, la saisie dans une fenêtre), puis
 * en conclusion « Capacité d'emprunt », marquée « Indicatif ». Plus de
 * « Mensualités qui se libèrent ». Les montants : `alignement-montants`.
 * Les champs de la fenêtre sont couverts par `fenetre-credit.test.tsx`.
 */
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

import { BlocCredits, creditVierge } from "@/components/crm/BlocCredits";
import { CLASSES_LIGNE_RESUME, STYLE_ENTETE } from "@/components/crm/LigneResume";
import { ModePresentationContext } from "@/components/commun/ModePresentation";
import type { Credit } from "@/lib/bilan-credits";
import type { ReferentielBilan } from "@/lib/bilan-revenus";
import { jourDeParis } from "@/lib/formats";

const REFERENTIEL = {
  parametres: {
    endettement: {
      seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5,
      taux_reference_20_ans_pct: 3.5, taux_reference_25_ans_pct: 4,
    },
  },
  credits: {
    types: [
      { code: "immo_rp", libelle: "Immobilier - résidence principale", immobilier: true },
      { code: "consommation", libelle: "Crédit à la consommation", immobilier: false },
      { code: "auto", libelle: "Crédit auto", immobilier: false },
    ],
    natures: [{ code: "amortissable", libelle: "Amortissable" }],
    garanties: [{ code: "aucune", libelle: "Aucune" }],
  },
} as unknown as ReferentielBilan;

const BIENS = [{ id: "bien:0", libelle: "Maison", type: "Résidence principale", description: "Maison", titulaire: "foyer" as const }];

const creditImmo: Credit = {
  id: "c1", type: "immo_rp", libelle: "Saisi d'avant", preteur: "Banque Exemple",
  titulaire: "foyer", bien_id: "bien:0", nature: "amortissable", periodicite: "mensuelle",
  capital_initial: "200 000", taux_nominal_pct: "3", duree_mois: "240",
  date_deblocage: "2021-01-01",
};
const creditAuto: Credit = {
  id: "c2", type: "auto", libelle: "Voiture", titulaire: "personne1", bien_id: null,
  mensualite: "300", capital_restant_du: "9000", date_valorisation: "2026-11-01",
  capital_initial: "15000", duree_mois: "48", date_deblocage: "2025-03-01", taux_nominal_pct: "4",
};

function afficher(credits: Credit[], onChange = vi.fn()) {
  const rendu = render(
    <BlocCredits
      credits={credits}
      biens={BIENS}
      personnes={[{ cle: "personne1", libelle: "Bernard" }, { cle: "personne2", libelle: "Wilfrid" }]}
      referentiel={REFERENTIEL}
      revenus={{ netRecurrent: 60000, netLocatif: 0 }}
      onChange={onChange}
    />,
  );
  return { onChange, ...rendu };
}

/** Un seul « Ajouter » dans l'en-tête,
 *  le type se choisit dans son menu (comme les Titres de sociétés). */
async function ajouterDepuisLeMenu(type: "Crédit immobilier" | "Autre crédit") {
  fireEvent.keyDown(screen.getByRole("button", { name: "Ajouter à Charges d'emprunt" }), { key: "Enter" });
  fireEvent.click(await screen.findByRole("menuitem", { name: type }));
}

describe("l'ajout d'un crédit", () => {
  it("un seul bouton « Ajouter », plus « Crédit immobilier » ni « Autre crédit » en tête", () => {
    afficher([]);
    expect(screen.getByRole("button", { name: "Ajouter à Charges d'emprunt" })).toHaveTextContent(/^Ajouter$/);
    expect(screen.queryByRole("button", { name: /Crédit immobilier|Autre crédit/ })).toBeNull();
  });

  it("« Ajouter » reste en « Présentation client »", () => {
    render(
      <ModePresentationContext.Provider value>
        <BlocCredits
          credits={[]} biens={BIENS} personnes={[{ cle: "personne1", libelle: "Bernard" }]}
          referentiel={REFERENTIEL} revenus={{ netRecurrent: 60000, netLocatif: 0 }} onChange={vi.fn()}
        />
      </ModePresentationContext.Provider>,
    );
    expect(screen.getByRole("button", { name: "Ajouter à Charges d'emprunt" })).toBeInTheDocument();
  });
});

const precede = (a: HTMLElement, b: HTMLElement) =>
  Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

describe("l'ordre du bloc Charges d'emprunt", () => {
  it("deux totaux seulement : passif total et total des mensualités", () => {
    afficher([creditImmo, creditAuto]);
    const zone = screen.getByTestId("totaux-emprunt").querySelector("[data-grille-totaux]")!.firstElementChild!;
    expect([...zone.children].slice(1).map((t) => t.firstElementChild?.textContent)).toEqual(["Passif total", "Total des mensualités"]);
    expect(screen.queryByText("Capacité d'emprunt résiduelle")).toBeNull();
    // Le taux d'endettement ne se lit qu'une fois, dans la capacité d'emprunt.
    expect(screen.getAllByText(/Taux d'endettement/)).toHaveLength(1);
    expect(screen.getByText("Taux d'endettement actuel")).toBeInTheDocument();
  });

  it("totaux, puis crédits, puis « Capacité d'emprunt » (plus d'échéancier entre les deux)", () => {
    afficher([creditImmo, creditAuto]);
    const totaux = screen.getByTestId("totaux-emprunt");
    const credit = screen.getByRole("button", { name: "Ouvrir le détail : Voiture" });
    const capacite = screen.getByText("Capacité d'emprunt");
    expect(precede(totaux, credit)).toBe(true);
    expect(precede(credit, capacite)).toBe(true);
    expect(screen.queryByText(/se libèrent/)).toBeNull();
  });

  it("la conclusion porte la mention « Indicatif »", () => {
    afficher([creditImmo, creditAuto]);
    expect(within(screen.getByTestId("synthese-emprunt")).getByText("Indicatif")).toBeInTheDocument();
  });
});

describe("La liste des crédits", () => {
  it("une ligne par crédit : le libellé généré pour l'immobilier, le libellé libre sinon", () => {
    afficher([creditImmo, creditAuto]);
    expect(screen.getByRole("button", { name: "Ouvrir le détail : Prêt résidence principale · Maison" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ouvrir le détail : Voiture" })).toBeInTheDocument();
    expect(screen.queryByText("Saisi d'avant")).toBeNull();
  });

  it("aucun calcul sous les crédits", () => {
    afficher([{ ...creditImmo, assurance: { prime_mensuelle: "60" } }]);
    for (const retire of ["Durée restante", "Intérêts totaux", "Assurance totale", "Coût total du crédit", "Montant total remboursé"]) {
      expect(screen.queryByText(retire)).toBeNull();
    }
  });

  it("cliquer un crédit ouvre sa fenêtre ; Enregistrer écrit la ligne", async () => {
    const { onChange } = afficher([creditImmo, creditAuto]);
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le détail : Voiture" }));
    const fenetre = await screen.findByRole("dialog");
    fireEvent.change(within(fenetre).getByLabelText("Établissement prêteur"), { target: { value: "Cetelem" } });
    fireEvent.click(within(fenetre).getByRole("button", { name: "Enregistrer" }));
    expect(onChange).toHaveBeenCalledWith([creditImmo, { ...creditAuto, preteur: "Cetelem" }]);
  });

  it("une échéance trimestrielle se lit ramenée au mois, assurance comprise", () => {
    afficher([{
      ...creditAuto, periodicite: "trimestrielle", mensualite: "900", assurance: { prime_mensuelle: "20" },
    }]);
    // 900 € par trimestre = 300 € par mois, plus 20 € de prime mensuelle.
    expect(screen.getByTestId("credit-par-mois").textContent?.replace(/\s/g, " ")).toBe("320 €/mois");
  });

  it("Enregistrer n'écrit que les champs modifiés : un changement fait entre-temps survit", async () => {
    const { onChange, rerender } = afficher([creditImmo, creditAuto]);
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le détail : Voiture" }));
    const fenetre = await screen.findByRole("dialog");
    // La fiche se rebase pendant que la fenêtre est ouverte (autre onglet).
    const rebase = { ...creditAuto, capital_restant_du: "8500", commentaire: "Relevé de novembre" };
    rerender(
      <BlocCredits
        credits={[creditImmo, rebase]} biens={BIENS}
        personnes={[{ cle: "personne1", libelle: "Bernard" }, { cle: "personne2", libelle: "Wilfrid" }]}
        referentiel={REFERENTIEL} revenus={{ netRecurrent: 60000, netLocatif: 0 }} onChange={onChange}
      />,
    );
    fireEvent.change(within(fenetre).getByLabelText("Établissement prêteur"), { target: { value: "Cetelem" } });
    fireEvent.click(within(fenetre).getByRole("button", { name: "Enregistrer" }));
    expect(onChange).toHaveBeenCalledWith([creditImmo, { ...rebase, preteur: "Cetelem" }]);
  });

  it("deux prêts sur le même bien se distinguent dans la liste (« PTZ · Maison »)", () => {
    afficher([creditImmo, { ...creditImmo, id: "c3", nature: "ptz" }]);
    expect(screen.getByRole("button", { name: "Ouvrir le détail : Prêt résidence principale · Maison" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ouvrir le détail : PTZ · Maison" })).toBeInTheDocument();
  });

  it("« Autre crédit » ouvre la fenêtre d'un autre crédit ; rien n'est ajouté avant Enregistrer", async () => {
    const { onChange } = afficher([]);
    await ajouterDepuisLeMenu("Autre crédit");
    const fenetre = await screen.findByRole("dialog");
    expect(within(fenetre).getByLabelText("Libellé du crédit")).toBeInTheDocument();
    expect(within(fenetre).queryByRole("combobox", { name: "Bien rattaché" })).toBeNull();
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.change(within(fenetre).getByLabelText("Libellé du crédit"), { target: { value: "Travaux" } });
    // Sans montant, « Enregistrer » reste éteint.
    expect(within(fenetre).getByRole("button", { name: "Enregistrer" })).toBeDisabled();
    fireEvent.change(within(fenetre).getByLabelText("Mensualité"), { target: { value: "250" } });
    fireEvent.click(within(fenetre).getByRole("button", { name: "Enregistrer" }));
    expect(onChange).toHaveBeenCalledTimes(1);
    // Aucun champ pré-rempli, le type de prêt compris (vide, calculé en amortissable).
    expect(onChange.mock.calls[0][0][0]).toMatchObject({ type: "consommation", libelle: "Travaux", nature: "" });
  });

  /* Un crédit immobilier se crée
     aussi d'ici, le bien se choisit dans la fenêtre ; son type suit le bien. */
  it("« Crédit immobilier » ouvre la fenêtre immobilière, le bien s'y choisit et donne le type", async () => {
    const { onChange } = afficher([]);
    await ajouterDepuisLeMenu("Crédit immobilier");
    const fenetre = await screen.findByRole("dialog");
    const menu = within(fenetre).getByRole("combobox", { name: "Bien rattaché" });
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    fireEvent.click(await screen.findByRole("option", { name: "Maison" }));
    fireEvent.change(within(fenetre).getByLabelText("Capital emprunté"), { target: { value: "200000" } });
    fireEvent.click(within(fenetre).getByRole("button", { name: "Enregistrer" }));
    expect(onChange.mock.calls[0][0][0]).toMatchObject({ type: "immo_rp", bien_id: "bien:0" });
  });

  it("« Crédit immobilier » sans aucun bien : la fenêtre le dit, le crédit s'enregistre non rattaché", async () => {
    const onChange = vi.fn();
    render(
      <BlocCredits
        credits={[]} biens={[]} personnes={[{ cle: "personne1", libelle: "Bernard" }]}
        referentiel={REFERENTIEL} revenus={{ netRecurrent: 60000, netLocatif: 0 }} onChange={onChange}
      />,
    );
    await ajouterDepuisLeMenu("Crédit immobilier");
    const fenetre = await screen.findByRole("dialog");
    expect(within(fenetre).getByTestId("aucun-bien")).toHaveTextContent("Aucun bien au patrimoine");
    fireEvent.change(within(fenetre).getByLabelText("Capital emprunté"), { target: { value: "200000" } });
    fireEvent.click(within(fenetre).getByRole("button", { name: "Enregistrer" }));
    expect(onChange.mock.calls[0][0][0]).toMatchObject({ type: "immo_rp", bien_id: null });
  });

  it("« Ajouter » puis Annuler : rien n'est ajouté", async () => {
    const { onChange } = afficher([]);
    await ajouterDepuisLeMenu("Autre crédit");
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Annuler" }));
    expect(onChange).not.toHaveBeenCalled();
  });

  it("supprimer un crédit passe par la corbeille de la ligne, avec confirmation", () => {
    const { onChange } = afficher([creditAuto]);
    fireEvent.click(screen.getByRole("button", { name: /Supprimer le crédit Voiture/ }));
    expect(onChange).not.toHaveBeenCalled();
    const confirmation = screen.getByRole("alertdialog");
    expect(confirmation).toHaveTextContent("Supprimer ce crédit ?");
    fireEvent.click(within(confirmation).getByRole("button", { name: "Supprimer" }));
    expect(onChange).toHaveBeenCalledWith([]);
  });

  it("les crédits immobiliers d'abord, puis les autres", () => {
    afficher([creditAuto, creditImmo]);
    expect(precede(screen.getByText("Crédits immobiliers"), screen.getByText("Autres crédits"))).toBe(true);
  });
});

describe("la capacité d'emprunt suit les taux de référence réglés", () => {
  const monter = (endettement: Record<string, number>) => render(
    <BlocCredits
      credits={[{ id: "c", type: "consommation", titulaire: "foyer", mensualite: "1000", capital_restant_du: "50000", date_valorisation: "2026-11-15" }]}
      biens={[]} personnes={[]}
      referentiel={{ ...REFERENTIEL, parametres: { endettement: { seuil_max_pct: 35, ponderation_locative_pct: 70, ecart_crd_alerte_pct: 5, ...endettement } } } as unknown as ReferentielBilan}
      revenus={{ netRecurrent: 60000, netLocatif: 0 }} onChange={vi.fn()}
    />,
  );
  // Espaces fines insécables des montants (`euros`) ramenées à l'espace.
  const valeur = (libelle: RegExp) => screen.getByText(libelle).nextElementSibling?.textContent?.replace(/\s/g, " ");

  it("750 €/mois disponibles : 129 319 € sur 20 ans à 3,5 %, 135 233 € une fois le taux réglé à 3 %", () => {
    // 35 % de 5 000 €/mois, moins 1 000 € engagés : 750 €/mois (vérifié à la main).
    const { unmount } = monter({ taux_reference_20_ans_pct: 3.5, taux_reference_25_ans_pct: 4 });
    expect(valeur(/Empruntable sur 20 ans \(3,5/)).toBe("129 319 €");
    expect(valeur(/Empruntable sur 25 ans \(4,0/)).toBe("142 089 €");
    unmount();
    monter({ taux_reference_20_ans_pct: 3, taux_reference_25_ans_pct: 4.5 });
    expect(valeur(/Empruntable sur 20 ans \(3,0/)).toBe("135 233 €");
    expect(valeur(/Empruntable sur 25 ans \(4,5/)).toBe("134 933 €");
  });

  it("le seuil d'endettement réglé se lit dans la note, plus de « 35 % » écrit en dur", async () => {
    monter({ seuil_max_pct: 40, taux_reference_20_ans_pct: 3.5, taux_reference_25_ans_pct: 4 });
    expect(screen.getByText(/Mensualité disponible \(jusqu'à 40/)).toBeInTheDocument();
    fireEvent.focus(screen.getByText("Capacité d'emprunt"));
    const note = await screen.findByRole("tooltip");
    expect(note).toHaveTextContent(/plafonné à 40\s%/);
    expect(note.textContent).not.toMatch(/35\s%/);
  });

  it("sans taux de référence servi, aucun chiffre deviné", () => {
    monter({});
    expect(valeur(/Empruntable sur 20 ans/)).toBe("-");
  });

  it("le total des mensualités dit l'assurance comprise", () => {
    monter({});
    expect(within(screen.getByTestId("totaux-emprunt")).getByText(/^1\s000\s€$/)).toBeInTheDocument();
  });
});

describe("creditVierge", () => {
  it("un crédit vierge n'a pas de commentaire, aucun type de prêt et se date du jour de Paris", () => {
    const vierge = creditVierge();
    expect(vierge.commentaire).toBeUndefined();
    expect(vierge.nature).toBe("");
    expect(vierge.date_valorisation).toBe(jourDeParis());
  });
});

describe("la saisie du CGP fait foi", () => {
  it("un capital restant dû saisi loin du calcul ne lève plus d'alerte d'écart", () => {
    afficher([{ ...creditImmo, capital_restant_du: "120 000", date_valorisation: "2026-01-01" }]);
    expect(screen.queryByText(/avec le calcul/)).toBeNull();
    expect(screen.queryByText(/écart de/i)).toBeNull();
  });
});

describe("le capital restant dû se lit une fois", () => {
  it("dans le total « Passif total », plus dans l'en-tête du bloc", () => {
    afficher([creditAuto]);
    const titre = screen.getByText("Charges d'emprunt");
    const entete = titre.closest(".flex.flex-wrap") as HTMLElement;
    expect(entete.textContent).not.toMatch(/Capital restant dû|9\s?000/);
    expect(within(screen.getByTestId("totaux-emprunt")).getByText("Passif total")).toBeInTheDocument();
    expect(within(screen.getByTestId("totaux-emprunt")).getByText(/9\s?000/)).toBeInTheDocument();
  });
});

/* Ce que la ligne d'un crédit dit de plus. */
describe("la ligne d'un crédit", () => {
  it("un crédit débloqué plus tard porte « à venir »", () => {
    afficher([{ ...creditAuto, id: "futur", date_deblocage: "2099-03-01", capital_restant_du: "", mensualite: "" }]);
    // Sa mensualité calculée est future : en sous-ligne, tiret dans la colonne.
    expect(screen.getByTestId("credit-a-venir").textContent?.replace(/\s/g, " "))
      .toMatch(/^à venir : \d+ €\/mois à partir du 01\/03\/2099$/);
    expect(screen.getByTestId("credit-par-mois").textContent).toBe("-");
  });

  it("pendant un différé : la mensualité de la période, puis celle d'après et sa date", () => {
    afficher([{
      ...creditImmo, id: "differe", date_deblocage: "2026-01-01", duree_mois: "360",
      nature: "differe_partiel", differe_mois: "120",
    }]);
    // 200 000 € à 3 % : 500 € d'intérêts par mois pendant le différé.
    expect(screen.getByTestId("credit-par-mois").textContent?.replace(/\s/g, " ")).toBe("500 €/mois");
    expect(screen.getByTestId("apres-differe").textContent?.replace(/\s/g, "")).toMatch(/^puis\d+€\/moisàpartirdu01\/01\/2036$/);
  });

  it("la corbeille d'une ligne est grise, comme les actifs", () => {
    afficher([creditAuto]);
    const corbeille = screen.getByRole("button", { name: "Supprimer le crédit Voiture" });
    expect(corbeille.className).toContain("text-muted-foreground");
    expect(corbeille.className).not.toContain("destructive");
  });
});

/* Les lignes de crédit au format des actifs. */
describe("la ligne d'un crédit, comme un actif", () => {
  it("le nom en gras, dessous « établissement · détenteur · fin MM/AAAA »", () => {
    afficher([creditImmo, creditAuto]);
    const [immo, auto] = screen.getAllByTestId("ligne-credit");
    const nom = within(immo).getByText("Prêt résidence principale · Maison");
    expect(nom.className).toContain("font-semibold");
    // Débloqué le 2021-01-01 sur 240 mois : fin le 01/01/2041.
    expect(within(immo).getByText("Banque Exemple · Commun · fin 01/2041")).toBeInTheDocument();
    // Le titulaire par son prénom ; débloqué le 2025-03-01 sur 48 mois.
    expect(within(auto).getByText("Bernard · fin 03/2029")).toBeInTheDocument();
  });

  it("deux colonnes alignées : capital restant dû, puis mensualité, sous un en-tête", () => {
    afficher([creditAuto]);
    // L'en-tête ne nomme que les colonnes de nombres.
    expect(screen.getByTestId("entete-credits").textContent).toBe("Restant dûMensualités");
    const ligne = screen.getByTestId("ligne-credit");
    expect(within(ligne).getByTestId("credit-restant-du").parentElement!.className).toMatch(/tabular-nums/);
    // « €/mois », comme le reste de la fiche.
    expect(within(ligne).getByTestId("credit-par-mois").textContent?.replace(/\s/g, " ")).toBe("300 €/mois");
    // La ligne et l'en-tête sur la même grille.
    const grilleEntete = screen.getByTestId("entete-credits").querySelector("[data-grille-entete]") as HTMLElement;
    const grille = ligne.querySelector("[data-grille-ligne]") as HTMLElement;
    expect(grilleEntete.className).toContain(grille.className);
    expect(grille.className).toBe(CLASSES_LIGNE_RESUME.credits.grille);
    // Un seul style d'en-tête de colonnes, 12 px, casse de phrase.
    expect(grilleEntete.className).toContain(STYLE_ENTETE);
  });

  it("un clic n'importe où sur la ligne l'ouvre, pas sur la corbeille", async () => {
    afficher([creditAuto]);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer le crédit Voiture" }));
    expect(screen.getByRole("alertdialog", { name: "Supprimer ce crédit ?" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Annuler" }));
    fireEvent.click(screen.getByTestId("ligne-credit"));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("plus de crayon : un clic sur la ligne ouvre le crédit", async () => {
    const { container } = afficher([creditAuto]);
    expect(container.querySelector(".lucide-pencil")).toBeNull();
    fireEvent.click(within(screen.getByTestId("ligne-credit")).getByText("Voiture"));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("un crédit incomplet ne porte plus d'alerte « Manque »", () => {
    const { container } = afficher([{ ...creditAuto, taux_nominal_pct: "", capital_initial: "" }]);
    expect(screen.queryByLabelText(/Manque/)).toBeNull();
    expect(container.querySelector(".lucide-triangle-alert, .lucide-alert-triangle")).toBeNull();
  });
});

describe("la ligne en lecture seule, et le détenteur dit", () => {
  it("fiche en lecture seule : la ligne ouvre le crédit, champs éteints, « Fermer » seul", async () => {
    render(
      <BlocCredits
        credits={[creditAuto]} biens={BIENS} lectureSeule
        personnes={[{ cle: "personne1", libelle: "Bernard" }, { cle: "personne2", libelle: "Wilfrid" }]}
        referentiel={REFERENTIEL} revenus={{ netRecurrent: 60000, netLocatif: 0 }} onChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le détail : Voiture" }));
    const fenetre = await screen.findByRole("dialog");
    expect(within(fenetre).getByLabelText("Établissement prêteur")).toBeDisabled();
    expect(within(fenetre).queryByRole("button", { name: "Enregistrer" })).toBeNull();
    expect(within(fenetre).getByRole("button", { name: "Fermer" })).toBeInTheDocument();
    // En lecture, ni Supprimer ni Annuler au pied.
    expect(within(fenetre).queryByRole("button", { name: "Supprimer" })).toBeNull();
    expect(within(fenetre).queryByRole("button", { name: "Annuler" })).toBeNull();
  });

  it("rattaché à un bien, la ligne dit le détenteur du bien, pas un titulaire d'avant", () => {
    afficher([{ ...creditImmo, titulaire: "personne2" }]);
    expect(screen.getByText("Banque Exemple · Commun · fin 01/2041")).toBeInTheDocument();
  });

  it("une personne seule : pas de détenteur dans la sous-ligne", () => {
    render(
      <BlocCredits
        credits={[creditImmo]} biens={BIENS} personnes={[{ cle: "personne1", libelle: "Bernard" }]}
        referentiel={REFERENTIEL} revenus={{ netRecurrent: 60000, netLocatif: 0 }} onChange={vi.fn()}
      />,
    );
    expect(screen.getByText("Banque Exemple · fin 01/2041")).toBeInTheDocument();
  });
});

/* Les prêts d'un même bien, groupés sous son nom. */
describe("les prêts d'un bien, groupés", () => {
  it("deux prêts sur la maison : son nom en tête, une fois, les deux prêts dessous", () => {
    afficher([creditImmo, creditAuto, { ...creditImmo, id: "c3", nature: "ptz" }]);
    const groupes = screen.getAllByTestId("groupe-du-bien");
    expect(groupes.map((g) => g.textContent)).toEqual(["Maison"]);
    const lignes = screen.getAllByTestId("ligne-credit").map((l) => l.querySelector("p")?.textContent);
    // Les prêts de la maison côte à côte, sous son nom, puis les autres crédits.
    expect(lignes).toEqual(["Prêt résidence principale · Maison", "PTZ · Maison", "Voiture"]);
    expect(precede(groupes[0], screen.getAllByTestId("ligne-credit")[0])).toBe(true);
  });

  it("un prêt seul sur son bien : pas de tête de groupe (son nom dit déjà le bien)", () => {
    afficher([creditImmo]);
    expect(screen.queryByTestId("groupe-du-bien")).toBeNull();
  });
});

/** Le bloc branché sur un état, comme dans la fiche : une suppression retire la ligne. */
function BlocEnEtat({ depart, onChange }: { depart: Credit[]; onChange: (credits: Credit[]) => void }) {
  const [credits, setCredits] = useState(depart);
  return (
    <BlocCredits
      credits={credits} biens={BIENS}
      personnes={[{ cle: "personne1", libelle: "Bernard" }, { cle: "personne2", libelle: "Wilfrid" }]}
      referentiel={REFERENTIEL} revenus={{ netRecurrent: 60000, netLocatif: 0 }}
      onChange={(suivants) => { setCredits(suivants); onChange(suivants); }}
    />
  );
}

describe("supprimer un crédit depuis sa fenêtre", () => {
  it("Supprimer, confirmé : le crédit part, la fenêtre se ferme, le focus va à la ligne suivante", async () => {
    const onChange = vi.fn();
    render(<BlocEnEtat depart={[creditAuto, { ...creditAuto, id: "c3", libelle: "Moto" }]} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le détail : Voiture" }));
    const fenetre = await screen.findByRole("dialog");
    fireEvent.click(within(fenetre).getByRole("button", { name: "Supprimer" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Supprimer" }));
    expect(onChange).toHaveBeenLastCalledWith([expect.objectContaining({ id: "c3" })]);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Ouvrir le détail : Moto" })));
  });

  it("le dernier crédit supprimé : le focus va à « Ajouter »", async () => {
    render(<BlocEnEtat depart={[creditAuto]} onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le détail : Voiture" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Supprimer" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Supprimer" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Ajouter à Charges d'emprunt" })));
  });

  it("en « Présentation client » : Supprimer au pied, comme hors présentation", async () => {
    render(
      <ModePresentationContext.Provider value>
        <BlocEnEtat depart={[creditAuto]} onChange={vi.fn()} />
      </ModePresentationContext.Provider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Ouvrir le détail : Voiture" }));
    expect(within(await screen.findByRole("dialog")).getByRole("button", { name: "Supprimer" })).toBeInTheDocument();
  });
});
