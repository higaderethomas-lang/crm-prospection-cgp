/**
 * Le champ dirigeant est un LIEN vers sa fiche, pas un nom.
 *
 * Le bouton d'entête existait déjà ; ce qui manquait, c'est que le nom
 * AFFICHÉ dans la carte en soit un. Il porte la provenance, comme tout lien
 * inter-fiches, et rouvre l'onglet Patrimoine professionnel.
 *
 * Roster fictif fermé : Paul Lefort.
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

/* UN VRAI LIEN : la carte vit dans le
   `fieldset` de lecture seule de l'onglet, qui éteint les boutons, jamais une
   navigation. Le test lit donc la cible du lien. */
import { CarteDirigeant } from "@/components/societe/CarteDirigeant";
import { nomComplet } from "@/lib/noms";

const LEFORT = {
  id: "dir-1", nom: "Lefort", prenom: "Paul", statut: "client",
  email: "paul.lefort@exemple.fr", telephone: "0601020304",
};

function monter(provenance = "?retour=prospects") {
  return render(
    <MemoryRouter>
      <CarteDirigeant dirigeant={LEFORT} provenance={provenance} />
    </MemoryRouter>,
  );
}

describe("La carte du dirigeant", () => {
  it("son nom ouvre SA fiche, sur l'onglet d'où l'on vient", () => {
    monter();
    expect(screen.getByRole("link", { name: nomComplet(LEFORT.prenom, LEFORT.nom) })).toHaveAttribute(
      "href", "/prospect/dir-1/fiche?retour=prospects#bilan-patrimoine-pro",
    );
  });

  it("sans provenance, le lien mène quand même à sa fiche", () => {
    monter("");
    expect(screen.getByRole("link", { name: nomComplet(LEFORT.prenom, LEFORT.nom) })).toHaveAttribute(
      "href", "/prospect/dir-1/fiche#bilan-patrimoine-pro",
    );
  });

  it("sans dirigeant, elle le dit et n'offre aucun lien", () => {
    render(
      <MemoryRouter>
        <CarteDirigeant dirigeant={undefined} provenance="" />
      </MemoryRouter>,
    );
    expect(screen.getByText(/Aucun dirigeant rattaché/)).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("le lien reste actif sous la lecture seule du responsable conformité", () => {
    render(
      <MemoryRouter>
        <fieldset disabled>
          <CarteDirigeant dirigeant={LEFORT} provenance="" />
        </fieldset>
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: nomComplet(LEFORT.prenom, LEFORT.nom) })).toBeTruthy();
  });
});
