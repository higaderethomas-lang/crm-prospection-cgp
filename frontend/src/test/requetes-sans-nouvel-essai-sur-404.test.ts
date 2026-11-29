/**
 * Une fiche hors périmètre ou inconnue
 * restait sept secondes sur « Chargement de la fiche... » avant « Personne
 * introuvable. », parce que le client de requêtes partagé retentait trois
 * fois chaque 404. Une ressource absente ne réapparaît pas au deuxième
 * essai : l'état d'erreur doit venir au premier refus.
 */
import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api-core";
import { optionsClientRequetes } from "@/lib/requetes";

function client() {
  // Délai de nouvel essai nul : le test mesure le NOMBRE d'appels, pas
  // l'attente entre eux.
  const options = optionsClientRequetes();
  return new QueryClient({
    defaultOptions: {
      queries: { ...options.defaultOptions?.queries, retryDelay: 0 },
    },
  });
}

describe("client de requêtes partagé", () => {
  it.each([404, 403, 429])("ne retente pas un %i", async (statut) => {
    const appel = vi.fn().mockRejectedValue(new ApiError(statut, "introuvable", "Personne introuvable."));
    await expect(client().fetchQuery({ queryKey: ["x", statut], queryFn: appel })).rejects.toThrow();
    expect(appel).toHaveBeenCalledTimes(1);
  });

  it("retente toujours une panne (500, réseau) trois fois", async () => {
    const appel = vi.fn().mockRejectedValue(new ApiError(500, "erreur", "Erreur."));
    await expect(client().fetchQuery({ queryKey: ["y"], queryFn: appel })).rejects.toThrow();
    expect(appel).toHaveBeenCalledTimes(4);
  });
});
