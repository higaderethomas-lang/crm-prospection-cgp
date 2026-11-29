/**
 * Un utilisateur SANS barre de filtres
 * (portefeuille propre) qui ouvre le lien `?reseau=` ou `?cabinet=` d'un autre
 * périmètre. Le serveur refuse l'identifiant étranger (404) :
 * la page tombait sur des écrans d'erreur. Même règle que la barre, posée dans
 * le hook d'adresse que partagent `/crm`, `/base-client` et `/analytics-crm` :
 * l'identifiant hors des référentiels sort de l'adresse, et aucune requête
 * filtrée ne part avant l'arrivée des référentiels (`pret`).
 */
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { useFiltresEquipeUrl, type ReferentielsPerimetre } from "@/hooks/useFiltresEquipeUrl";

const SIENS = {
  reseaux: [{ id: "r-sien" }],
  cabinets: [{ id: "c-sien" }],
};

function monter(adresse: string, referentiels: ReferentielsPerimetre) {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={[adresse]}>{children}</MemoryRouter>
  );
  return renderHook(
    (props: { referentiels: ReferentielsPerimetre }) => ({
      equipe: useFiltresEquipeUrl(props.referentiels),
      adresse: useLocation().search,
    }),
    { wrapper, initialProps: { referentiels } },
  );
}

describe("un périmètre étranger dans l'adresse", () => {
  it("ne part à aucune requête tant que les référentiels ne sont pas arrivés", () => {
    /* `filtres` sans l'identifiant, c'était une requête
       SANS FILTRE (tout le groupe pour un Master), puis la même, filtrée.
       Les écrans attendent `pret` (`enabled`) : rien ne part. */
    const { result } = monter("/crm?reseau=r-etranger&cabinet=c-etranger", {});
    expect(result.current.equipe.pret).toBe(false);
    // Rien n'est jugé sur une liste pas encore arrivée : l'adresse reste.
    expect(result.current.adresse).toContain("reseau=r-etranger");
  });

  it("le sien attend aussi les référentiels, puis part filtré", () => {
    const { result, rerender } = monter("/crm?cabinet=c-sien", {});
    expect(result.current.equipe.pret).toBe(false);
    rerender({ referentiels: { data: SIENS } });
    expect(result.current.equipe.pret).toBe(true);
    expect(result.current.equipe.filtres.cabinet_id).toBe("c-sien");
  });

  it("sans filtre dans l'adresse, rien n'attend les référentiels", () => {
    const { result } = monter("/crm?tab=pipe", {});
    expect(result.current.equipe.pret).toBe(true);
  });

  it("sort de l'adresse dès que les référentiels disent qu'il est étranger", async () => {
    const { result } = monter("/crm?reseau=r-etranger&cabinet=c-etranger&tab=pipe", { data: SIENS });
    // Rejeté : il ne part pas, et les requêtes partent sans lui.
    expect(result.current.equipe.pret).toBe(true);
    expect(result.current.equipe.filtres.reseau_id).toBeUndefined();
    expect(result.current.equipe.filtres.cabinet_id).toBeUndefined();
    await waitFor(() => expect(result.current.adresse).toBe("?tab=pipe"));
  });

  it("garde le sien, une fois les référentiels arrivés", () => {
    const { result, rerender } = monter("/crm?reseau=r-sien&cabinet=c-sien", {});
    rerender({ referentiels: { data: SIENS } });
    expect(result.current.equipe.filtres).toMatchObject({
      reseau_id: "r-sien",
      cabinet_id: "c-sien",
    });
    expect(result.current.adresse).toContain("reseau=r-sien");
  });

  it("passe tel quel si les référentiels sont en échec : le serveur garde la règle", () => {
    const { result } = monter("/crm?reseau=r-sien", { isError: true });
    expect(result.current.equipe.pret).toBe(true);
    expect(result.current.equipe.filtres.reseau_id).toBe("r-sien");
  });
});
