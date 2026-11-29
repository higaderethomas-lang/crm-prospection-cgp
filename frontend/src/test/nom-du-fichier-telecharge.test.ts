/**
 * Le nom sous lequel un document tombe dans les téléchargements
 * (`lib/telechargement.ts`).
 *
 * **Pourquoi ce fichier existe** : la lecture de `Content-Disposition` est la
 * seule pièce du téléchargement qui se teste sans navigateur, et sa branche
 * RFC 5987 (`filename*=UTF-8''…`) n'est jouée par **aucune** de nos routes -
 * le serveur translittère ses noms et écrit la forme simple
 * (`rapports/formats.nom_de_fichier`). Sans test direct, cette branche vivrait
 * dans le module sans que rien ne l'exécute jamais ; elle est là pour les
 * documents déposés par des tiers, qui arrivent parfois avec des accents.
 *
 * Le repli compte autant que le reste : quand le serveur n'annonce rien, ce
 * qui tombe dans le dossier du conseiller doit rester lisible plutôt que de
 * porter un identifiant.
 */
import { describe, expect, it } from "vitest";
import { nomDuFichier } from "@/lib/telechargement";

const REPLI = "document.pdf";

describe("nomDuFichier", () => {
  it("lit la forme simple, celle que nos routes écrivent", () => {
    expect(
      nomDuFichier(
        'attachment; filename="proposition-camille-roux-2026-08-28.pdf"',
        REPLI,
      ),
    ).toBe("proposition-camille-roux-2026-08-28.pdf");
  });

  it("accepte la forme simple sans guillemets", () => {
    expect(nomDuFichier("attachment; filename=annexe-frais.pdf", REPLI)).toBe(
      "annexe-frais.pdf",
    );
  });

  it("préfère la forme étendue, qui seule survit aux accents", () => {
    // `inline` et non `attachment` : le questionnaire figé sert encore ainsi,
    // et le nom se lit de la même façon.
    expect(
      nomDuFichier(
        "inline; filename=\"releve-echeance.pdf\"; filename*=UTF-8''relev%C3%A9-%C3%A9ch%C3%A9ance.pdf",
        REPLI,
      ),
    ).toBe("relevé-échéance.pdf");
  });

  it("retombe sur la forme simple quand l'encodage étendu est cassé", () => {
    // `%E9` seul n'est pas de l'UTF-8 valide : `decodeURIComponent` lève, et
    // un document sans nom vaut mieux qu'une exception dans un geste de clic.
    expect(
      nomDuFichier(
        "attachment; filename=\"repli.pdf\"; filename*=UTF-8''caf%E9.pdf",
        REPLI,
      ),
    ).toBe("repli.pdf");
  });

  it("sans en-tête, le repli de l'appelant", () => {
    expect(nomDuFichier(null, REPLI)).toBe(REPLI);
    expect(nomDuFichier("", REPLI)).toBe(REPLI);
  });

  it("en-tête présent mais muet sur le nom : le repli aussi", () => {
    expect(nomDuFichier("attachment", REPLI)).toBe(REPLI);
  });
});
