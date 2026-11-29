/**
 * Le retour du navigateur ne quitte pas une saisie gardée sans confirmation
 * (`hooks/useGardeSortie`).
 *
 * Joué sous un vrai `BrowserRouter`, celui de l'application : c'est son
 * historique qui range l'index de la page dans `history.state.idx`, et c'est
 * son écouteur `popstate` que la garde doit devancer.
 *
 * Joué dans l'ordre de Chromium : sur `window`,
 * Chromium appelle les écouteurs `popstate` dans l'ordre où ils ont été posés,
 * capture ou non, alors que jsdom passe ceux en capture d'abord. Le drapeau de
 * capture est donc retiré de chaque pose, avant tout import : seul l'ordre
 * d'enregistrement décide, comme dans le navigateur.
 */
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.hoisted(() => {
  const poser = window.addEventListener.bind(window);
  const retirer = window.removeEventListener.bind(window);
  type Pose = (type: string, ecouteur: EventListenerOrEventListenerObject) => void;
  const w = window as unknown as { addEventListener: Pose; removeEventListener: Pose };
  w.addEventListener = (type, ecouteur) => poser(type, ecouteur);
  w.removeEventListener = (type, ecouteur) => retirer(type, ecouteur);
});

import { useGardeSortie } from "@/hooks/useGardeSortie";

function Saisie() {
  const [modifiee, setModifiee] = useState(false);
  const garde = useGardeSortie(modifiee);
  return (
    <div>
      <button onClick={() => setModifiee(true)}>Modifier</button>
      {garde.sortieEnAttente && (
        <div role="alertdialog">
          <button onClick={garde.annulerSortie}>Rester</button>
          <button onClick={garde.confirmerSortie}>Quitter</button>
        </div>
      )}
      <Link to="/liste">Liste</Link>
    </div>
  );
}

function Lieu() {
  return <p data-testid="lieu">{useLocation().pathname}</p>;
}

function afficher() {
  window.history.replaceState(null, "", "/liste");
  render(
    <BrowserRouter>
      <Lieu />
      <Routes>
        <Route path="/liste" element={<Link to="/saisie">Saisir</Link>} />
        <Route path="/saisie" element={<Saisie />} />
      </Routes>
    </BrowserRouter>,
  );
}

const lieu = () => screen.getByTestId("lieu").textContent;

afterEach(() => {
  window.history.replaceState(null, "", "/");
});

describe("le retour du navigateur sur une saisie gardée", () => {
  it("ramène l'historique, demande, et part sur confirmation", async () => {
    afficher();
    fireEvent.click(screen.getByText("Saisir"));
    expect(lieu()).toBe("/saisie");
    fireEvent.click(screen.getByText("Modifier"));

    await act(async () => {
      window.history.back();
    });
    await screen.findByRole("alertdialog");
    await waitFor(() => expect(window.location.pathname).toBe("/saisie"));
    expect(lieu()).toBe("/saisie");

    fireEvent.click(screen.getByText("Quitter"));
    await waitFor(() => expect(lieu()).toBe("/liste"));
  });

  it("laisse le retour libre tant que rien n'est modifié", async () => {
    afficher();
    fireEvent.click(screen.getByText("Saisir"));
    await act(async () => {
      window.history.back();
    });
    await waitFor(() => expect(lieu()).toBe("/liste"));
  });
});
