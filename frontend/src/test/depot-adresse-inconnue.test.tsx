/**
 * Une adresse inconnue sous `/depot` (`/depot/<jeton>/questionnaire`, une
 * famille mal tapée, `/depot/`) n'ouvre pas l'écran de connexion du
 * conseiller. Le client final doit lire le message du portail, jamais la
 * porte du CRM.
 *
 * Derrière un jeton, le message ne dit pas « Ce lien n'est plus valable »
 * alors que le lien l'est. Seule la PAGE est inconnue ; le lien de base
 * dira lui-même s'il a expiré.
 */
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import App from "@/App";
import { MESSAGE_LIEN_INVALIDE } from "@/lib/api-depot-public";

afterEach(() => {
  window.history.pushState({}, "", "/");
});

describe("une adresse inconnue du portail", () => {
  it.each([
    "/depot/k7m2-p9x4/questionnaire",
    "/depot/k7m2-p9x4/questionnaire/connaissanc",
    "/depot/k7m2-p9x4/questionnaire/risque",
  ])("%s dit que la page n'existe pas, pas que le lien a expiré", async (chemin) => {
    window.history.pushState({}, "", chemin);
    render(<App />);
    expect(await screen.findByText(/Cette page n'existe pas/)).toBeInTheDocument();
    expect(screen.queryByText(MESSAGE_LIEN_INVALIDE)).toBeNull();
    expect(screen.getByRole("link", { name: "Retour" })).toHaveAttribute("href", "/depot/k7m2-p9x4");
    expect(screen.queryByLabelText(/Mot de passe/i)).toBeNull();
  });

  it("/depot/ sans jeton garde le message du lien mort", async () => {
    window.history.pushState({}, "", "/depot/");
    render(<App />);
    expect(await screen.findByText(MESSAGE_LIEN_INVALIDE)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Mot de passe/i)).toBeNull();
  });
});
