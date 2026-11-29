/**
 * Le bouton qui accuse réception.
 *
 * Ce qui est verrouillé ici : le check apparaît sur un succès, PAS sur un
 * refus - c'est la seule façon de se tromper qui compte. Un bouton qui
 * confirme une copie qui n'a pas eu lieu ment à l'utilisateur, et le mensonge
 * est indétectable puisque le presse-papier ne se relit pas.
 */
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { BoutonGeste, DUREE_CONFIRMATION_MS } from "@/components/commun/BoutonGeste";
import { Copy } from "lucide-react";

describe("BoutonGeste", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => vi.useRealTimers());

  const check = () => document.querySelector(".lucide-check");

  it("montre le check après un geste réussi, puis rend l'icône d'origine", async () => {
    render(<BoutonGeste icone={Copy} onGeste={() => undefined}>Copier le lien</BoutonGeste>);
    expect(check()).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Copier le lien" }));
    await waitFor(() => expect(check()).not.toBeNull());

    act(() => vi.advanceTimersByTime(DUREE_CONFIRMATION_MS + 50));
    await waitFor(() => expect(check()).toBeNull());
  });

  it("attend la promesse avant de confirmer", async () => {
    let resoudre: (v: unknown) => void = () => {};
    render(
      <BoutonGeste icone={Copy} onGeste={() => new Promise((r) => { resoudre = r; })}>
        Envoyer
      </BoutonGeste>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Envoyer" }));
    /* Pendant l'attente : ni check, ni second clic possible. */
    expect(check()).toBeNull();
    expect(screen.getByRole("button", { name: "Envoyer" })).toBeDisabled();

    resoudre(undefined);
    await waitFor(() => expect(check()).not.toBeNull());
  });

  it("ne confirme pas quand le geste rend false", async () => {
    render(<BoutonGeste icone={Copy} onGeste={() => false}>Copier le lien</BoutonGeste>);
    fireEvent.click(screen.getByRole("button", { name: "Copier le lien" }));
    await Promise.resolve();
    expect(check()).toBeNull();
  });

  it("ne confirme pas quand le geste lève", async () => {
    render(
      <BoutonGeste icone={Copy} onGeste={() => Promise.reject(new Error("nope"))}>
        Enregistrer
      </BoutonGeste>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Enregistrer" })).not.toBeDisabled(),
    );
    expect(check()).toBeNull();
  });
});
