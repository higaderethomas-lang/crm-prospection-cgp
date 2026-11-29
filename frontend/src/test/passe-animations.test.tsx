/**
 * Les animations : ce que le mouvement ne doit PAS casser, et les règles qui le déclenchent.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { Copy } from "lucide-react";

import { BoutonGeste } from "@/components/commun/BoutonGeste";
import { CocheReussite } from "@/components/commun/CocheReussite";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { fondreApresSquelette, secouer } from "@/lib/mouvement";

/** jsdom n'a pas `Element.animate` : on le pose pour compter les appels. */
function poserAnimate() {
  const animate = vi.fn();
  (HTMLElement.prototype as unknown as { animate: unknown }).animate = animate;
  return animate;
}
afterEach(() => {
  delete (HTMLElement.prototype as unknown as { animate?: unknown }).animate;
  vi.restoreAllMocks();
});

describe("onglets : la pastille qui glisse", () => {
  it("sans mesure possible (jsdom), l'onglet actif garde son propre fond", () => {
    render(
      <Tabs defaultValue="a">
        <TabsList>
          <TabsTrigger value="a">Leads</TabsTrigger>
          <TabsTrigger value="b">Prospects</TabsTrigger>
        </TabsList>
      </Tabs>,
    );
    const liste = screen.getByRole("tablist");
    expect(liste).not.toHaveAttribute("data-glisse");
    expect(liste.querySelector("span[aria-hidden]")).toHaveClass("hidden");
    expect(screen.getAllByRole("tab")).toHaveLength(2);
  });

  it("mesurée, la pastille se pose sur l'onglet actif et le suit", async () => {
    const largeur = vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(80);
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(32);
    vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(function (this: HTMLElement) {
      return this.textContent === "Prospects" ? 84 : 4;
    });
    vi.spyOn(HTMLElement.prototype, "offsetTop", "get").mockReturnValue(4);
    render(
      <Tabs defaultValue="a">
        <TabsList>
          <TabsTrigger value="a">Leads</TabsTrigger>
          <TabsTrigger value="b">Prospects</TabsTrigger>
        </TabsList>
      </Tabs>,
    );
    const liste = screen.getByRole("tablist");
    const pastille = liste.querySelector("span[aria-hidden]") as HTMLElement;
    expect(liste).toHaveAttribute("data-glisse");
    expect(pastille).not.toHaveClass("hidden");
    expect(pastille.style.transform).toBe("translate(4px, 4px)");
    expect(pastille.style.width).toBe("80px");

    const prospects = screen.getByRole("tab", { name: "Prospects" });
    fireEvent.mouseDown(prospects, { button: 0 });
    fireEvent.focus(prospects);
    // Le MutationObserver répond en microtâche.
    await act(async () => { await Promise.resolve(); });
    expect(prospects).toHaveAttribute("data-state", "active");
    expect(pastille.style.transform).toBe("translate(84px, 4px)");
    expect(largeur).toHaveBeenCalled();
  });

  it("`sansPastille` : la barre qui peint son onglet actif n'en reçoit pas", () => {
    render(
      <Tabs defaultValue="a">
        <TabsList sansPastille>
          <TabsTrigger value="a">Composition</TabsTrigger>
        </TabsList>
      </Tabs>,
    );
    expect(screen.getByRole("tablist").querySelector("span[aria-hidden]")).toBeNull();
  });
});

describe("BoutonGeste : l'icône qui arrive se pose", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); });

  it("pas d'entrée animée au premier rendu, une à la confirmation", () => {
    render(<BoutonGeste icone={Copy} onGeste={() => undefined}>Copier</BoutonGeste>);
    const bouton = screen.getByRole("button", { name: "Copier" });
    expect(bouton.querySelector(".icone-entre")).toBeNull();
    fireEvent.click(bouton);
    expect(bouton.querySelector(".icone-entre .lucide-check")).not.toBeNull();
  });
});

describe("gestes rejoués à la main", () => {
  it("secouer joue 280 ms, et rien sous mouvement réduit", () => {
    const animate = poserAnimate();
    const el = document.createElement("div");
    secouer(el);
    expect(animate).toHaveBeenCalledTimes(1);
    expect(animate.mock.calls[0][1]).toEqual({ duration: 280 });

    const avant = window.matchMedia;
    window.matchMedia = ((q: string) => ({ ...avant(q), matches: true })) as typeof window.matchMedia;
    secouer(el);
    window.matchMedia = avant;
    expect(animate).toHaveBeenCalledTimes(1);
  });

  it("le contenu ne monte en fondu que s'il remplace un squelette", () => {
    const animate = poserAnimate();
    function Fiche() {
      const [charge, setCharge] = useState(false);
      if (!charge) return <button onClick={() => setCharge(true)}><Skeleton /></button>;
      return <div ref={fondreApresSquelette}>Wilfrid BOUVIER</div>;
    }
    // Servi par le cache : aucun squelette n'est parti, pas de fondu.
    const direct = render(<div ref={fondreApresSquelette}>Wilfrid BOUVIER</div>);
    expect(animate).not.toHaveBeenCalled();
    direct.unmount();

    render(<Fiche />);
    fireEvent.click(screen.getByRole("button"));
    expect(screen.getByText("Wilfrid BOUVIER")).toBeInTheDocument();
    expect(animate).toHaveBeenCalledTimes(1);
    expect(animate.mock.calls[0][1]).toMatchObject({ duration: 300 });
  });
});

describe("CocheReussite", () => {
  it("garde le dessin rond + coche, masqué aux lecteurs d'écran", () => {
    const { container } = render(<CocheReussite />);
    const svg = container.querySelector("svg.coche-reussite");
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg?.querySelector("circle")).not.toBeNull();
    expect(svg?.querySelector("path.coche-trait")).not.toBeNull();
  });
});

describe("CocheReussite, état retrouvé", () => {
  it("`anime` à faux pose la coche déjà tracée", () => {
    const { container } = render(<CocheReussite anime={false} />);
    expect(container.querySelector(".coche-reussite")).toBeNull();
    expect(container.querySelector(".coche-trait")).toBeNull();
    expect(container.querySelector("svg path")).not.toBeNull();
  });
});
