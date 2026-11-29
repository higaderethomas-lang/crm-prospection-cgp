/**
 * Le signataire se DÉSIGNE, il ne se tape pas.
 *
 * Désignation explicite du signataire / président : le dirigeant n'est pas
 * forcément le décisionnaire.
 *
 * Les champs texte libres du bloc 03 ne pouvaient pas relier le signataire à
 * une personne : un nom tapé ne se retrouve nulle part, et rien ne garantit
 * qu'il désigne quelqu'un dont on a la pièce d'identité.
 *
 * Roster fictif fermé : Paul Lefort (dirigeant), Pascal Fournier, Gisèle
 * Weber.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

vi.mock("@/lib/api-base-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api-base-client")>()),
  designerSignataire: vi.fn(),
}));

import { SelecteurSignataire } from "@/components/societe/SelecteurSignataire";
import { optionsSignataire } from "@/components/societe/donnees";
import { designerSignataire } from "@/lib/api-base-client";

const LEFORT = { id: "dir-1", nom: "Lefort", prenom: "Paul" };
const be = (id: string, nom: string, prenom: string) => ({
  id: `lien-${id}`, personne_id: id, civilite: null, nom, prenom,
  email: null, telephone: null, date_naissance: null,
  statut: "prospect", nature: "physique",
  part_detenue: null, est_signataire: false,
});
const FOURNIER = be("pp-1", "Fournier", "Pascal");
const WEBER = be("pp-2", "Weber", "Gisèle");

describe("Qui a le droit de signer", () => {
  it("le dirigeant y figure, MÊME sans être bénéficiaire effectif", () => {
    /** Le coeur de la règle : le dirigeant n'est pas forcément le
     *  décisionnaire, mais il l'est le plus souvent. */
    const options = optionsSignataire(LEFORT, [FOURNIER]);
    expect(options.map((o) => o.personneId)).toEqual(["dir-1", "pp-1"]);
    expect(options[0].role).toBe("Dirigeant");
  });

  it("tous les bénéficiaires effectifs y figurent", () => {
    /** `nomComplet` majuscule le patronyme (règle motivée par le KYC) :
     *  tout nom affiché passe par elle. */
    const options = optionsSignataire(LEFORT, [FOURNIER, WEBER]);
    expect(options.map((o) => o.libelle)).toEqual([
      "Paul LEFORT", "Pascal FOURNIER", "Gisèle WEBER",
    ]);
  });

  it("le dirigeant AUSSI bénéficiaire effectif n'y figure qu'une fois", () => {
    /** Deux lignes pour la même personne feraient croire à deux rôles
     *  distincts, et l'une des deux ne serait jamais la bonne. */
    const options = optionsSignataire(LEFORT, [be("dir-1", "Lefort", "Paul")]);
    expect(options).toHaveLength(1);
    expect(options[0].role).toBe("Dirigeant");
  });

  it("une holding bénéficiaire effectif n'y figure pas : une société ne tient pas un stylo", () => {
    /** Une holding peut être rattachée comme bénéficiaire
     *  effectif ; la proposer comme signataire ferait partir l'enveloppe
     *  sans personne pour signer. Le serveur la refuse (409
     *  `signataire_invalide`), l'écran ne la propose pas. */
    const HOLDING = { ...be("soc-2", "Bellerive Obligations Convictions", ""), nature: "morale" };
    const options = optionsSignataire(LEFORT, [FOURNIER, HOLDING]);
    expect(options.map((o) => o.personneId)).toEqual(["dir-1", "pp-1"]);
  });

  it("sans dirigeant rattaché, seuls les bénéficiaires y figurent", () => {
    expect(optionsSignataire(undefined, [FOURNIER]).map((o) => o.personneId))
      .toEqual(["pp-1"]);
  });
});

function monter(signataireId: string | null = null) {
  const onChange = vi.fn();
  render(
    <SelecteurSignataire
      societeId="soc-1" dirigeant={LEFORT} beneficiaires={[FOURNIER]}
      signataireId={signataireId} onChange={onChange}
    />,
  );
  return onChange;
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.clearAllMocks());

describe("Le sélecteur de signataire", () => {
  it("nomme le signataire en place", () => {
    monter("pp-1");
    expect(screen.getByRole("combobox").textContent).toContain("Pascal FOURNIER");
  });

  it("un signataire non résolu ne se lit pas comme une absence", () => {
    /** Cas courant : le signataire est le dirigeant, et `ficheDirigeant` est
     *  une seconde requête, pas encore revenue. Cas persistant :
     *  `listerBeneficiaires` en erreur alors qu'un signataire existe. Dans
     *  les deux cas, `signataireId` ne correspond à AUCUNE option connue ici
     *  : le déclencheur ne doit ni rester vide, ni afficher « Personne
     *  désignée » (ce serait faux, un signataire existe bel et bien). */
    monter("id-pas-encore-resolu");
    expect(screen.getByRole("combobox").textContent).toContain("Signataire non identifié");
  });

  it("choisir quelqu'un l'envoie au serveur, et le déclencheur le montre", async () => {
    /** Radix ouvre au `pointerdown` et au clavier, jamais sur un `click`
     *  synthétique : jsdom n'a pas de PointerEvent, on passe par le clavier
     *  - qui est de toute façon le chemin que l'accessibilité doit
     *  garantir. */
    vi.mocked(designerSignataire).mockResolvedValue({ signataire_id: "pp-1" });
    const onChange = monter();

    fireEvent.keyDown(screen.getByRole("combobox"), { key: "Enter" });
    const option = await screen.findByRole("option", { name: /Pascal FOURNIER/ });
    fireEvent.keyDown(option, { key: "Enter" });

    await waitFor(() =>
      expect(vi.mocked(designerSignataire)).toHaveBeenCalledWith("soc-1", "pp-1"),
    );
    expect(onChange).toHaveBeenCalled();
    /** Le point qui manquait : rien ne vérifiait que l'ÉCRAN montre le
     *  résultat, seulement que le serveur avait été appelé. Sans état
     *  optimiste, `signataireId` (la propriété, contrôlée par le parent) ne
     *  bouge qu'après un second aller-retour que ce test ne simule pas : le
     *  déclencheur resterait sur « Personne désignée ». */
    await waitFor(() =>
      expect(screen.getByRole("combobox").textContent).toContain("Pascal FOURNIER"),
    );
  });

  it("l'optimisme CÈDE dès que le parent tranche autrement", async () => {
    /** LE FILET DU MÉCANISME DE CESSION. L'état optimiste comble l'attente
     *  du second aller-retour ; il ne doit jamais SURVIVRE à la réponse du
     *  parent, sinon l'écran affiche durablement un choix que le serveur a
     *  pu refuser ou corriger. En retirant le seul
     *  `useEffect(() => setChoixLocal(null), [signataireId])`, tout le
     *  reste du fichier restait vert : ce test est le seul à le tenir. */
    vi.mocked(designerSignataire).mockResolvedValue({ signataire_id: "pp-1" });
    const onChange = vi.fn();
    const vue = (signataireId: string | null) => (
      <SelecteurSignataire
        societeId="soc-1" dirigeant={LEFORT} beneficiaires={[FOURNIER]}
        signataireId={signataireId} onChange={onChange}
      />
    );
    const { rerender } = render(vue(null));

    fireEvent.keyDown(screen.getByRole("combobox"), { key: "Enter" });
    fireEvent.keyDown(
      await screen.findByRole("option", { name: /Pascal FOURNIER/ }),
      { key: "Enter" },
    );
    await waitFor(() =>
      expect(screen.getByRole("combobox").textContent).toContain("Pascal FOURNIER"),
    );

    rerender(vue("dir-1"));

    expect(screen.getByRole("combobox").textContent).toContain("Paul LEFORT");
    expect(screen.getByRole("combobox").textContent).not.toContain("Pascal FOURNIER");
  });

  it("la désignation se retire, et le déclencheur le montre", async () => {
    vi.mocked(designerSignataire).mockResolvedValue({ signataire_id: null });
    monter("pp-1");

    fireEvent.keyDown(screen.getByRole("combobox"), { key: "Enter" });
    const option = await screen.findByRole("option", { name: /Aucun signataire désigné/ });
    fireEvent.keyDown(option, { key: "Enter" });

    await waitFor(() =>
      expect(vi.mocked(designerSignataire)).toHaveBeenCalledWith("soc-1", null),
    );
    await waitFor(() =>
      expect(screen.getByRole("combobox").textContent).toContain("Aucun signataire désigné"),
    );
  });
});
