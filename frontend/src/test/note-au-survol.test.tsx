/**
 * Une toute petite note au survol qui dit à quoi sert un bouton, un badge ou une tuile. Un composant, utilisé partout.
 */
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { Note } from "@/components/commun/Note";

describe("Note", () => {
  it("affiche son texte quand le déclencheur prend le focus (clavier) ou le survol", async () => {
    render(<Note texte="Ce que fait ce bouton"><button type="button">Bouton</button></Note>);
    expect(screen.queryByRole("tooltip")).toBeNull();
    fireEvent.focus(screen.getByRole("button", { name: "Bouton" }));
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Ce que fait ce bouton");
  });
});
