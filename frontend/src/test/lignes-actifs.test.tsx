/**
 * La ligne de résumé partagée et la fenêtre d'un actif.
 * - nom en gras, « établissement · détenteur » en petit, montant sous le
 *   total du bloc, puis Dupliquer et corbeille ; une seule grille ;
 * - l'icône de note, la note en bas de la fenêtre, masquées en
 *   présentation client ;
 * - « Enregistrer » éteint tant que l'actif est incomplet.
 * - la règle du livret unique (`lib/livret-unique`).
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ModePresentationContext } from "@/components/commun/ModePresentation";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import { CLASSES_LIGNE_RESUME } from "@/components/crm/LigneResume";
import { EtiquetteDetenteur, LigneActif } from "@/components/crm/patrimoine/LigneActif";
import { livretEnDouble } from "@/lib/livret-unique";

const ligneAv = (props: Partial<Parameters<typeof LigneActif>[0]> = {}) => (
  <LigneActif
    id="placement-0" nom="Assurance-vie" titre="Assurance-vie" sousTitre="Assureur Luxembourg Exemple"
    etiquette={<EtiquetteDetenteur libelle="Romy" />} montant="120 000 €"
    surOuvrir={() => {}} surDupliquer={() => {}} surSupprimer={() => {}} {...props}
  />
);

describe("la ligne compacte", () => {
  it("nom en gras, puis « établissement · détenteur » en petit, en clair", () => {
    render(ligneAv());
    expect(screen.getByText("Assurance-vie")).toHaveClass("font-semibold");
    const sous = screen.getByTestId("sous-titre-ligne");
    expect(sous).toHaveTextContent(/^Assureur Luxembourg Exemple · Romy$/);
    expect(sous).toHaveClass("text-xs");
    // Le détenteur n'est plus une pastille.
    expect(screen.getByTestId("etiquette-detenteur").className).not.toMatch(/rounded-full|bg-/);
  });

  it("une seule grille : le montant au bord droit de la zone, actions au bord droit", () => {
    render(ligneAv());
    const rangee = screen.getByTestId("ligne-actif");
    const grille = rangee.querySelector("[data-grille-ligne]") as HTMLElement;
    expect(grille.className).toBe(CLASSES_LIGNE_RESUME.actifs.grille);
    // Le montant sous le total du bloc, les actions dans la colonne fixe sous
    // « Ajouter ».
    expect(grille.className).toContain("grid-cols-[minmax(0,1fr)_6rem]");
    // Nom et montant : la zone cliquable, le montant en dernière colonne.
    const zone = screen.getByRole("button", { name: "Ouvrir le détail : Assurance-vie" });
    expect(zone.className).toContain("grid-cols-[minmax(0,1fr)_auto]");
    expect(zone.children).toHaveLength(2);
    expect(zone.children[1]).toHaveTextContent("120 000 €");
    // Puis Dupliquer et la corbeille, dans la dernière colonne.
    const actions = grille.children[1] as HTMLElement;
    expect(actions.className).toContain("justify-end");
    expect(within(actions).getAllByRole("button").map((b) => b.getAttribute("aria-label")))
      .toEqual(["Dupliquer Assurance-vie", "Supprimer Assurance-vie"]);
  });

  it("sans « Dupliquer » (bien immobilier), la corbeille reste dans la même colonne", () => {
    render(ligneAv({ surDupliquer: undefined }));
    const grille = screen.getByTestId("ligne-actif").querySelector("[data-grille-ligne]") as HTMLElement;
    expect(grille.className).toBe(CLASSES_LIGNE_RESUME.actifs.grille);
    expect(within(grille.children[1] as HTMLElement).getAllByRole("button").map((b) => b.getAttribute("aria-label")))
      .toEqual(["Supprimer Assurance-vie"]);
  });

  it("toute la ligne ouvre le détail, au-delà de la grille ; ni ses boutons ni la confirmation de la corbeille", () => {
    const surOuvrir = vi.fn();
    const surDupliquer = vi.fn();
    render(ligneAv({ surOuvrir, surDupliquer }));
    fireEvent.click(screen.getByTestId("ligne-actif"));
    expect(surOuvrir).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole("button", { name: "Dupliquer Assurance-vie" }));
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Assurance-vie" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Annuler" }));
    expect(surDupliquer).toHaveBeenCalledOnce();
    expect(surOuvrir).toHaveBeenCalledOnce();
  });

  it("une note remplie s'annonce avec la ligne, sans changer son nom", () => {
    render(ligneAv({ note: "Clause démembrée" }));
    const zone = screen.getByRole("button", { name: "Ouvrir le détail : Assurance-vie" });
    expect(zone).toHaveAccessibleDescription("Avec une note");
  });

  it("sans établissement, le détenteur seul ; sans l'un ni l'autre, pas de seconde ligne", () => {
    const { unmount } = render(ligneAv({ sousTitre: undefined }));
    expect(screen.getByTestId("sous-titre-ligne")).toHaveTextContent(/^Romy$/);
    unmount();
    render(ligneAv({ sousTitre: undefined, etiquette: undefined }));
    expect(screen.queryByTestId("sous-titre-ligne")).toBeNull();
  });

  it("la corbeille pose la question qu'on lui donne", () => {
    const surSupprimer = vi.fn();
    render(ligneAv({ nom: "Prêt Banque Exemple", titre: "Prêt Banque Exemple", montant: "180 000 €", question: "Supprimer ce crédit ?", surSupprimer }));
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Prêt Banque Exemple" }));
    expect(screen.getByRole("alertdialog", { name: "Supprimer ce crédit ?" })).toBeInTheDocument();
  });
});

describe("l'icône de note sur la ligne", () => {
  it("remplie : une icône, sans le texte, sur la ligne du nom ; un clic sur l'icône ouvre l'actif", () => {
    const surOuvrir = vi.fn();
    render(ligneAv({ note: "Clause démembrée", surOuvrir }));
    const icone = screen.getByTestId("icone-note");
    // Pas de colonne réservée à l'icône, elle suit le nom.
    expect(icone.parentElement).toBe(screen.getByText("Assurance-vie").parentElement);
    expect(screen.queryByText("Clause démembrée")).toBeNull();
    fireEvent.click(icone);
    expect(surOuvrir).toHaveBeenCalledOnce();
  });

  it("vide ou faite d'espaces : pas d'icône", () => {
    render(ligneAv({ note: "   " }));
    expect(screen.queryByTestId("icone-note")).toBeNull();
  });

  it("en présentation client, l'icône de note (interne) se masque, les actions restent", () => {
    render(<ModePresentationContext.Provider value>{ligneAv({ note: "Frais 0,5 %" })}</ModePresentationContext.Provider>);
    expect(screen.queryByTestId("icone-note")).toBeNull();
    expect(screen.getAllByRole("button", { name: /Dupliquer|Supprimer/ }).length).toBeGreaterThan(0);
  });
});

describe("la fenêtre d'un actif", () => {
  const fenetre = (props: Partial<Parameters<typeof FenetreActif>[0]> = {}) => (
    <FenetreActif titre="Supports financiers : Assurance-vie" idLigne="x" neuf={false} lectureSeule={false} surFermer={() => {}} {...props}>
      <input aria-label="Montant" />
    </FenetreActif>
  );

  it("la note en dernier, après les champs ; masquée en présentation client", () => {
    const surMaj = vi.fn();
    const { unmount } = render(fenetre({ note: { valeur: "", surMaj } }));
    const champs = within(screen.getByRole("dialog")).getAllByRole("textbox");
    expect(champs.map((c) => c.getAttribute("aria-label") ?? c.closest("label")?.textContent)).toEqual(["Montant", "Note"]);
    fireEvent.change(champs[1], { target: { value: "UC 40 %" } });
    expect(surMaj).toHaveBeenCalledWith("UC 40 %");
    unmount();
    render(<ModePresentationContext.Provider value>{fenetre({ note: { valeur: "UC 40 %", surMaj } })}</ModePresentationContext.Provider>);
    expect(screen.queryByRole("textbox", { name: "Note" })).toBeNull();
  });

  it("« Enregistrer » éteint tant que l'actif est incomplet", () => {
    const surFermer = vi.fn();
    render(fenetre({ enregistrable: false, surFermer }));
    const bouton = screen.getByRole("button", { name: "Enregistrer" });
    expect(bouton).toBeDisabled();
    fireEvent.click(bouton);
    expect(surFermer).not.toHaveBeenCalled();
  });
});

describe("un seul Livret A, LDDS ou LEP par personne", () => {
  type Ligne = { type: string; qui: string | null };
  const lignes: Ligne[] = [
    { type: "Livret A", qui: "romy" },
    { type: "Livret A", qui: "jean" },
    { type: "LDDS", qui: "romy" },
    { type: "Livret A", qui: "romy" },
    { type: "Compte sur livret", qui: "romy" },
    { type: "Compte sur livret", qui: "romy" },
    { type: "LEP", qui: null },
    { type: "LEP", qui: null },
  ];
  const qui = (l: Ligne) => l.qui;

  it("le second Livret A de Romy est signalé, et le premier aussi", () => {
    expect(livretEnDouble(lignes, 3, qui)).toBe("Livret A");
    expect(livretEnDouble(lignes, 0, qui)).toBe("Livret A");
  });

  it("un Livret A chacun, un LDDS à côté du Livret A : rien", () => {
    expect(livretEnDouble(lignes, 1, qui)).toBeNull();
    expect(livretEnDouble(lignes, 2, qui)).toBeNull();
  });

  it("un livret non réglementé en double, un détenteur inconnu : rien", () => {
    expect(livretEnDouble(lignes, 5, qui)).toBeNull();
    expect(livretEnDouble(lignes, 7, qui)).toBeNull();
  });
});
