/**
 * Le repli d'une ligne supprimée :
 * la ligne quitte l'état tout de suite (l'enregistrement et l'annulation n'en
 * savent rien), et une copie inerte se replie à sa place.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";

import { BandeauAnnulation, useAnnulation } from "@/components/commun/Annulation";
import { BlocPlacements, type LignePlacement } from "@/components/crm/BlocPlacements";
import { replierLigne } from "@/lib/mouvement";

type Anim = { onfinish: (() => void) | null; oncancel: (() => void) | null; finish: () => void };

/** jsdom n'a pas `Element.animate` : on le pose, et on garde les animations. */
function poserAnimate() {
  const animations: Anim[] = [];
  const animate = vi.fn(() => {
    const a: Anim = { onfinish: null, oncancel: null, finish: () => a.onfinish?.() };
    animations.push(a);
    return a;
  });
  (HTMLElement.prototype as unknown as { animate: unknown }).animate = animate;
  return { animate, animations };
}
afterEach(() => {
  delete (HTMLElement.prototype as unknown as { animate?: unknown }).animate;
  vi.restoreAllMocks();
});

/** Quelques images : `replierLigne` attend le rendu, puis renonce. */
const images = async (n = 6) => {
  for (let k = 0; k < n; k++) await new Promise((r) => requestAnimationFrame(() => r(null)));
};

function Liste({ table = false, clesParNom = false, depart = ["Livret A", "Livret jeune", "PEL"] }: {
  table?: boolean; clesParNom?: boolean; depart?: string[];
}) {
  const [lignes, setLignes] = useState(depart);
  const annulation = useAnnulation();
  const retirer = (i: number) => {
    const partante = lignes[i];
    setLignes((l) => l.filter((_, r) => r !== i));
    annulation.proposer("z", "Ligne supprimée.", () =>
      setLignes((l) => [...l.slice(0, i), partante, ...l.slice(i)]));
  };
  const bouton = (nom: string, i: number) => (
    <button
      type="button" aria-label={`Supprimer ${nom}`}
      onClick={(e) => { replierLigne(e.currentTarget); retirer(i); }}
    >x</button>
  );
  if (table) {
    return (
      <table><tbody data-testid="liste">
        {lignes.map((nom, i) => (
          <tr key={i} data-ligne><td id={`cellule-${i}`}>{nom}</td><td>{bouton(nom, i)}</td></tr>
        ))}
      </tbody></table>
    );
  }
  return (
    <>
      <div data-testid="liste">
        {lignes.length === 0 ? <p>Aucune ligne.</p> : <p>Entête</p>}
        {lignes.map((nom, i) => (
          <div key={clesParNom ? nom : i} data-ligne id={`ligne-${i}`}>{nom}{bouton(nom, i)}</div>
        ))}
      </div>
      <BandeauAnnulation annulation={annulation} zone="z" />
    </>
  );
}

const enfants = () => Array.from(screen.getByTestId("liste").children) as HTMLElement[];
const textes = () => enfants().map((e) => e.textContent);
const fantomes = () => enfants().filter((e) => e.hasAttribute("data-fantome"));

describe("replierLigne", () => {
  it("une copie inerte prend la place de la ligne retirée, puis s'en va", async () => {
    const { animate, animations } = poserAnimate();
    render(<Liste />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret jeune" }));

    await waitFor(() => expect(animate).toHaveBeenCalledTimes(1));
    expect(textes()).toEqual(["Entête", "Livret Ax", "Livret jeunex", "PELx"]);
    const fantome = enfants()[2];
    expect(fantome).toHaveAttribute("aria-hidden", "true");
    expect(fantome.hasAttribute("inert")).toBe(true);
    expect(fantome.hasAttribute("id")).toBe(false);
    expect(fantome.hasAttribute("data-ligne")).toBe(false);
    // La copie ne se lit pas : un seul bouton par ligne restante.
    expect(screen.queryByRole("button", { name: "Supprimer Livret jeune" })).toBeNull();

    act(() => animations[0].onfinish?.());
    expect(textes()).toEqual(["Entête", "Livret Ax", "PELx"]);
  });

  it("liste à clés par nom (la ligne cliquée est vraiment démontée) : même place", async () => {
    const { animate } = poserAnimate();
    render(<Liste clesParNom />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret jeune" }));
    await waitFor(() => expect(animate).toHaveBeenCalledTimes(1));
    expect(textes()).toEqual(["Entête", "Livret Ax", "Livret jeunex", "PELx"]);
  });

  it("la dernière ligne se replie aussi, quand l'état vide prend la place de l'entête", async () => {
    const { animate } = poserAnimate();
    render(<Liste depart={["Livret A"]} />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret A" }));
    await waitFor(() => expect(animate).toHaveBeenCalledTimes(1));
    expect(textes()).toEqual(["Aucune ligne.", "Livret Ax"]);
  });

  it("deux suppressions rapides : chaque copie à sa place", async () => {
    const { animate } = poserAnimate();
    render(<Liste depart={["A", "B", "C", "D"]} />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer B" }));
    await waitFor(() => expect(animate).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: "Supprimer C" }));
    await waitFor(() => expect(animate).toHaveBeenCalledTimes(2));
    expect(textes()).toEqual(["Entête", "Ax", "Bx", "Cx", "Dx"]);
    expect(fantomes().map((e) => e.textContent)).toEqual(["Bx", "Cx"]);
  });

  it("annuler pendant le repli termine la copie avant de rendre la ligne", async () => {
    const { animate } = poserAnimate();
    render(<Liste />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret jeune" }));
    await waitFor(() => expect(animate).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(fantomes()).toHaveLength(0);
    expect(textes()).toEqual(["Entête", "Livret Ax", "Livret jeunex", "PELx"]);
  });

  it("dans un tableau, la copie se range dans une ligne d'une seule cellule", async () => {
    const { animate } = poserAnimate();
    render(<Liste table />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret A" }));

    await waitFor(() => expect(animate).toHaveBeenCalledTimes(1));
    const [fantome, ...restantes] = enfants();
    expect(fantome.tagName).toBe("TR");
    const cellule = fantome.querySelector(":scope > td") as HTMLTableCellElement;
    expect(cellule.colSpan).toBe(2);
    expect(cellule.textContent).toContain("Livret A");
    expect(fantome.querySelector("[id]")).toBeNull();
    expect(restantes.map((e) => e.textContent)).toEqual(["Livret jeunex", "PELx"]);
  });

  it("sans Element.animate ou sous mouvement réduit, rien n'est inséré", async () => {
    render(<Liste />);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret jeune" }));
    await images();
    expect(enfants()).toHaveLength(3);

    const { animate } = poserAnimate();
    vi.spyOn(window, "matchMedia").mockReturnValue({ matches: true } as MediaQueryList);
    fireEvent.click(screen.getByRole("button", { name: "Supprimer PEL" }));
    await images();
    expect(animate).not.toHaveBeenCalled();
    expect(enfants()).toHaveLength(2);
  });
});

describe("le branchement sur une vraie liste", () => {
  const ligne = (type: string): LignePlacement => ({
    type, etablissement: "", encours: "", dateOuverture: "", bloc: "disponibilites",
  });
  function Placements({ surSupprimer }: { surSupprimer?: (rang: number) => void }) {
    const [placements, setPlacements] = useState([ligne("Livret A"), ligne("Livret jeune")]);
    return (
      <BlocPlacements
        bloc="disponibilites" icone={null} placements={placements}
        ouvert={null} enNombre={() => 0} classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={() => {}} surFermer={() => {}} surMaj={() => {}} surDupliquer={() => {}}
        surSupprimer={surSupprimer ?? ((rang) => setPlacements((l) => l.filter((_, r) => r !== rang)))}
        surAjouter={() => {}} lectureSeule={false}
      />
    );
  }

  /** La corbeille demande confirmation (« Supprimer cet actif ? »). */
  const supprimerLivretJeune = () => {
    fireEvent.click(screen.getByRole("button", { name: "Supprimer Livret jeune" }));
    fireEvent.click(within(screen.getByRole("alertdialog", { name: "Supprimer cet actif ?" })).getByRole("button", { name: "Supprimer" }));
  };

  it("la corbeille d'un placement replie sa ligne, une fois confirmée", async () => {
    const { animate } = poserAnimate();
    render(<Placements />);
    supprimerLivretJeune();
    await waitFor(() => expect(animate).toHaveBeenCalledTimes(1));
    expect(document.querySelector("[data-fantome]")?.textContent).toContain("Livret jeune");
  });

  it("une suppression qui ne retire rien ne pose aucune copie", async () => {
    const { animate } = poserAnimate();
    const surSupprimer = vi.fn();
    render(<Placements surSupprimer={surSupprimer} />);
    supprimerLivretJeune();
    expect(surSupprimer).toHaveBeenCalledWith(1);
    await images();
    expect(animate).not.toHaveBeenCalled();
  });
});
