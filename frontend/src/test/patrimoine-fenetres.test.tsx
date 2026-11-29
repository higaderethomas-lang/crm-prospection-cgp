/**
 * Les briques de la saisie des actifs.
 * - la fenêtre d'un actif (titre, « Annuler » d'une ligne neuve,
 *   focus rendu à la ligne) ;
 * - la ligne de résumé (clic et clavier, « Dupliquer », corbeille
 *   confirmée, masqués en présentation client) ;
 * - le détenteur en étiquettes, « Enfant ▾ » ;
 * - la légende de la synthèse en colonnes, à côté de l'anneau.
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { ModePresentationContext } from "@/components/commun/ModePresentation";
import { EtiquettesDetenteur } from "@/components/crm/patrimoine/EtiquettesDetenteur";
import { FenetreActif } from "@/components/crm/patrimoine/FenetreActif";
import { EtiquetteDetenteur, LigneActif } from "@/components/crm/patrimoine/LigneActif";
import { SynthesePatrimoine } from "@/components/crm/SynthesePatrimoine";

function ligne(props: Partial<Parameters<typeof LigneActif>[0]> = {}) {
  const surOuvrir = vi.fn();
  const surDupliquer = vi.fn();
  const surSupprimer = vi.fn();
  render(
    <LigneActif
      id="placement-0" nom="Livret A" titre="Livret A" sousTitre="Banque Exemple"
      etiquette={<EtiquetteDetenteur libelle="Gisèle" />} montant="5 000 €"
      surOuvrir={surOuvrir} surDupliquer={surDupliquer} surSupprimer={surSupprimer} {...props}
    />,
  );
  return { surOuvrir, surDupliquer, surSupprimer };
}

describe("la ligne de résumé", () => {
  it("un clic, Entrée ou Espace ouvrent le détail", () => {
    const { surOuvrir } = ligne();
    const bouton = screen.getByRole("button", { name: "Ouvrir le détail : Livret A" });
    fireEvent.click(bouton);
    fireEvent.keyDown(bouton, { key: "Enter" });
    fireEvent.keyDown(bouton, { key: " " });
    expect(surOuvrir).toHaveBeenCalledTimes(3);
  });

  it("une seule étiquette de détenteur, le montant à droite", () => {
    ligne();
    expect(screen.getAllByTestId("etiquette-detenteur")).toHaveLength(1);
    expect(screen.getByText("Gisèle")).toBeInTheDocument();
    expect(screen.getByText("5 000 €")).toHaveClass("font-semibold");
  });

  it("Dupliquer, en gris ; la corbeille demande « Supprimer cet actif ? »", () => {
    const { surDupliquer, surSupprimer } = ligne();
    const dupliquer = screen.getByRole("button", { name: "Dupliquer Livret A" });
    const corbeille = screen.getByRole("button", { name: "Supprimer Livret A" });
    expect(dupliquer.className).not.toMatch(/destructive/);
    expect(corbeille.className).not.toMatch(/destructive/);
    fireEvent.click(dupliquer);
    expect(surDupliquer).toHaveBeenCalledOnce();

    fireEvent.click(corbeille);
    const confirmation = screen.getByRole("alertdialog", { name: "Supprimer cet actif ?" });
    fireEvent.click(within(confirmation).getByRole("button", { name: "Annuler" }));
    expect(surSupprimer).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret A" }));
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Supprimer" }));
    expect(surSupprimer).toHaveBeenCalledOnce();
  });

  it("pas de « Dupliquer » quand la ligne n'en a pas (bien immobilier)", () => {
    ligne({ surDupliquer: undefined });
    expect(screen.queryByRole("button", { name: /Dupliquer/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Supprimer Livret A" })).toBeInTheDocument();
  });

  it("en présentation client, « Dupliquer » et corbeille restent ; la ligne s'ouvre", () => {
    render(
      <ModePresentationContext.Provider value>
        <LigneActif id="l" nom="Livret jeune" titre="Livret jeune" montant="1 €" surOuvrir={() => {}} surDupliquer={() => {}} surSupprimer={() => {}} />
      </ModePresentationContext.Provider>,
    );
    expect(screen.getByRole("button", { name: /Dupliquer/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Supprimer/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ouvrir le détail : Livret jeune" })).toBeInTheDocument();
  });

  it("un contrat d'enfant porte son prénom et un pictogramme enfant", () => {
    render(<EtiquetteDetenteur enfant libelle="Wilfrid" />);
    expect(screen.getByTestId("etiquette-detenteur")).toHaveTextContent("Wilfrid");
    expect(screen.getByLabelText("Enfant")).toBeInTheDocument();
  });
});

describe("la fenêtre d'un actif", () => {
  function Banc({ neuf, surFermer }: { neuf: boolean; surFermer: (r: "enregistrer" | "annuler") => void }) {
    const [ouverte, setOuverte] = useState(false);
    return (
      <>
        <div id="placement-3" tabIndex={0}>Ligne</div>
        <button type="button" onClick={() => setOuverte(true)}>Ajouter</button>
        {ouverte && (
          <FenetreActif
            titre="Ajouter : Supports financiers" idLigne="placement-3" neuf={neuf} lectureSeule={false}
            surFermer={(r) => { setOuverte(false); surFermer(r); }} surSupprimer={() => {}}
          >
            <input aria-label="Montant" />
          </FenetreActif>
        )}
      </>
    );
  }

  it("titrée ; « Annuler » sur une ligne neuve ; le focus revient à la ligne, pas au bouton « Ajouter »", async () => {
    const surFermer = vi.fn();
    render(<Banc neuf surFermer={surFermer} />);
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    expect(screen.getByRole("dialog", { name: "Ajouter : Supports financiers" })).toBeInTheDocument();
    // Une ligne neuve n'a rien à supprimer : « Annuler » la retire.
    expect(within(screen.getByRole("dialog")).queryByRole("button", { name: "Supprimer" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(surFermer).toHaveBeenCalledWith("annuler");
    await waitFor(() => expect(document.activeElement?.id).toBe("placement-3"));
  });

  it("une ligne existante : « Supprimer » (confirmé) et « Enregistrer », pas d'« Annuler »", () => {
    const surFermer = vi.fn();
    render(<Banc neuf={false} surFermer={surFermer} />);
    fireEvent.click(screen.getByRole("button", { name: "Ajouter" }));
    const fenetre = screen.getByRole("dialog");
    expect(within(fenetre).queryByRole("button", { name: "Annuler" })).toBeNull();
    expect(within(fenetre).getByRole("button", { name: "Supprimer" })).toBeInTheDocument();
    fireEvent.click(within(fenetre).getByRole("button", { name: "Enregistrer" }));
    expect(surFermer).toHaveBeenCalledWith("enregistrer");
  });

  it("en présentation client, la fenêtre garde Supprimer et Enregistrer", () => {
    render(
      <ModePresentationContext.Provider value>
        <FenetreActif titre="Détail" idLigne="x" neuf={false} lectureSeule={false} surFermer={() => {}} surSupprimer={() => {}}>
          <input aria-label="Montant" />
        </FenetreActif>
      </ModePresentationContext.Provider>,
    );
    // Le CGP modifie devant le client : pas de « Fermer » seul.
    expect(screen.getByRole("button", { name: "Supprimer" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enregistrer" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Fermer" })).toBeNull();
  });

  it("en lecture seule, les champs sont éteints et la fenêtre se ferme par « Fermer »", () => {
    render(
      <FenetreActif titre="Détail" idLigne="x" neuf={false} lectureSeule surFermer={() => {}} surSupprimer={() => {}}>
        <input aria-label="Montant" />
      </FenetreActif>,
    );
    expect(screen.getByLabelText("Montant")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Fermer" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Supprimer" })).toBeNull();
  });
});

describe("le détenteur en étiquettes", () => {
  const OPTIONS = [{ cle: "personne:g", libelle: "Gisèle" }, { cle: "personne:p", libelle: "Pierre" }];
  const ENFANTS = [{ rang: 0, prenom: "Bastien", cle: "enfant:e1" }, { rang: 1, prenom: "Wilfrid", cle: null }];

  it("les prénoms, l'étiquette retenue enfoncée, puis « Enfant ▾ »", () => {
    render(<EtiquettesDetenteur options={OPTIONS} enfants={ENFANTS} cible="personne:p" surChoix={() => {}} surEnfant={() => {}} />);
    const groupe = screen.getByRole("group", { name: "Détenteur" });
    expect(within(groupe).getAllByRole("button").map((b) => b.textContent)).toEqual(["Gisèle", "Pierre", "Enfant"]);
    expect(within(groupe).getByRole("button", { name: "Pierre" })).toHaveAttribute("aria-pressed", "true");
    // Un déclencheur de menu, sans `aria-pressed`.
    expect(within(groupe).getByRole("button", { name: "Enfant" })).not.toHaveAttribute("aria-pressed");
  });

  it("le menu « Enfant ▾ » propose les prénoms et rend le rang choisi", async () => {
    const surEnfant = vi.fn();
    render(<EtiquettesDetenteur options={OPTIONS} enfants={ENFANTS} cible="Commun" surChoix={() => {}} surEnfant={surEnfant} />);
    fireEvent.keyDown(screen.getByRole("button", { name: "Enfant" }), { key: "Enter" });
    fireEvent.click(await screen.findByRole("menuitem", { name: "Wilfrid" }));
    expect(surEnfant).toHaveBeenCalledWith(1);
  });

  it("un contrat d'enfant allume « Enfant » à son prénom", () => {
    render(<EtiquettesDetenteur options={OPTIONS} enfants={ENFANTS} cible="enfant:e1" surChoix={() => {}} surEnfant={() => {}} />);
    expect(screen.getByRole("button", { name: "Enfant : Bastien" })).toHaveAttribute("data-retenu", "oui");
  });

  it("sans enfant rattaché, pas de menu", () => {
    render(<EtiquettesDetenteur options={OPTIONS} enfants={[]} cible={null} surChoix={() => {}} surEnfant={() => {}} />);
    expect(screen.queryByRole("button", { name: /Enfant/ })).toBeNull();
  });
  /* Pas trois styles « retenu » selon le rang (gris-bleu, contour or, beige
     plein), ni un anneau de focus bleu qui passerait pour une sélection. */
  it("un seul style retenu, quel que soit le rang, et un focus clavier aux couleurs de la charte", () => {
    const classes = (cible: string) => {
      const { unmount } = render(
        <EtiquettesDetenteur options={[...OPTIONS, { cle: "Commun", libelle: "Commun" }]} enfants={ENFANTS} cible={cible} surChoix={() => {}} surEnfant={() => {}} />,
      );
      const retenue = screen.getAllByRole("button").find((b) => b.getAttribute("aria-pressed") === "true" || b.dataset.retenu === "oui")!;
      const c = retenue.className;
      unmount();
      return c;
    };
    const styles = ["personne:g", "personne:p", "Commun"].map(classes);
    expect(new Set(styles).size).toBe(1);
    // L'enfant retenu (un déclencheur de menu) porte le même beige plein.
    expect(classes("enfant:e1")).toContain("bg-secondary text-secondary-foreground border-secondary");
    expect(styles[0]).toContain("bg-secondary");
    expect(styles[0]).toContain("focus-visible:outline-none");
    expect(styles[0]).toContain("focus-visible:ring-accent");
    expect(styles[0]).not.toMatch(/bg-primary\/10|bg-accent\/10/);
  });
});

describe("la légende de la synthèse", () => {
  it("chaque ligne en colonnes : pastille, classe, pourcentage, montant, sur une liste à la largeur de son contenu", () => {
    render(
      <SynthesePatrimoine
        parts={[{ code: "immobilier", nom: "Immobilier", valeur: 570000 }, { code: "comptes", nom: "Disponibilités bancaires", valeur: 130000 }]}
        valeurNette={700000} passif={0}
      />,
    );
    const legende = screen.getByTestId("legende-patrimoine");
    expect(legende.className).toMatch(/w-fit/);
    const immobilier = within(legende).getAllByRole("listitem")[0];
    expect(immobilier.className).toMatch(/grid-cols-subgrid/);
    expect([...immobilier.children].map((e) => e.textContent?.replace(/[\u202f\xa0]/g, " "))).toEqual(["", "Immobilier", "81 %", "570 000 €"]);
  });
});
