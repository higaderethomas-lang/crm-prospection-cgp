/**
 * Les deux listes de la carte Signature : titres et réseaux
 * sociaux.
 *
 * Régression : le libellé « Réseaux
 * sociaux » et le bouton « Ajouter un réseau » se chevauchaient tant
 * qu'aucun réseau n'était saisi. Cause : le conteneur empilait par MARGES
 * (`space-y-*`), alors qu'un `<label>` et un `<button>` sont tous deux des
 * éléments EN LIGNE - sans rangée de saisie (un bloc) pour s'intercaler,
 * rien ne forçait le retour à la ligne.
 *
 * Le test porte sur la CAUSE (la mise en page du conteneur), pas sur des
 * pixels : jsdom ne fait aucun rendu visuel, une assertion de position
 * serait vide de sens.
 */
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

import { CarteSignature } from "@/components/reglages/CarteSignature";
import type { SignatureMail } from "@/lib/api-reglages";

vi.mock("@/hooks/useReglages", () => ({
  usePoserSignatureMail: () => ({ mutate: vi.fn(), isPending: false }),
  usePoserSignatureStructuree: () => ({ mutate: vi.fn(), isPending: false }),
  useReinitialiserSignatureMail: () => ({ mutate: vi.fn(), isPending: false }),
  useSupprimerSignatureStructuree: () => ({ mutate: vi.fn(), isPending: false }),
  useTeleverserImageSignature: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));

const SIGNATURE: SignatureMail = {
  texte: "Wilfrid BOUVIER",
  personnalisee: true,
  html: "Wilfrid BOUVIER",
  structuree: {
    nom: "Wilfrid BOUVIER",
    titres: [],
    photo_url: "",
    logo_url: "",
    email: "",
    telephone: "",
    adresse: "",
    site_web: "",
    liens_sociaux: [],
    distinction: null,
    mentions_legales: "",
  },
  mentions_cabinet: "",
};

/** Le formulaire est REPLIÉ au départ (il occupait
 *  sinon tout l'écran des Réglages) : ces tests portent sur ses champs, ils
 *  le déplient d'abord. */
function deplier() {
  fireEvent.click(screen.getByRole("button", { name: "Modifier" }));
}

/** Le conteneur de la liste : le parent commun du libellé et du bouton. */
function conteneurDe(libelle: string, bouton: string): HTMLElement {
  const texte = screen.getByText(libelle);
  const ajouter = screen.getByRole("button", { name: new RegExp(bouton) });
  let noeud: HTMLElement | null = texte.parentElement;
  while (noeud && !noeud.contains(ajouter)) noeud = noeud.parentElement;
  if (!noeud) throw new Error(`Aucun conteneur commun pour « ${libelle} »`);
  return noeud;
}

describe("listes de la carte Signature, liste vide", () => {
  it.each([
    ["Réseaux sociaux", "Ajouter un réseau"],
    ["Titres et fonctions", "Ajouter un titre"],
  ])("%s : le libellé et le bouton d'ajout ne partagent pas la ligne", (
    libelle, bouton,
  ) => {
    render(<CarteSignature signature={SIGNATURE} />);
    deplier();
    const conteneur = conteneurDe(libelle, bouton);
    // Une colonne flex force le retour à la ligne quoi qu'il arrive ;
    // `space-y-*` ne posait que des marges, sans effet entre deux éléments
    // en ligne.
    expect(conteneur.className).toContain("flex-col");
  });

  it("le bouton d'ajout ne s'étire pas sur toute la largeur", () => {
    /** La colonne garde l'étirement par défaut pour que les rangées de
     *  saisie prennent la largeur : c'est donc au bouton de se recadrer. */
    render(<CarteSignature signature={SIGNATURE} />);
    deplier();
    expect(
      screen.getByRole("button", { name: /Ajouter un réseau/ }).className,
    ).toContain("self-start");
  });
});
