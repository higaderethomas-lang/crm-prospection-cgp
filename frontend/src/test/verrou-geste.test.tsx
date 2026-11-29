/**
 * Le verrou d'un geste qui écrit (`hooks/useVerrouGeste`) : un double clic
 * n'écrit qu'une fois.
 */
import { renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useVerrouGeste } from "@/hooks/useVerrouGeste";

describe("useVerrouGeste", () => {
  it("ne laisse partir qu'un geste tant que le premier n'a pas répondu", () => {
    const { result } = renderHook(() => useVerrouGeste());
    expect(result.current.prendre()).toBe(true);
    expect(result.current.prendre()).toBe(false);
  });

  it("se rend à la réponse, succès ou refus, avant le rappel", () => {
    const { result } = renderHook(() => useVerrouGeste());
    const surSucces = vi.fn(() => {
      // Le rappel peut rejouer le geste : le verrou est déjà rendu.
      expect(result.current.prendre()).toBe(true);
      result.current.rendre();
    });
    const rappels = result.current.liberant({ onSuccess: surSucces });

    result.current.prendre();
    rappels.onSuccess?.(undefined, undefined, undefined);
    expect(surSucces).toHaveBeenCalledTimes(1);

    result.current.prendre();
    result.current.liberant({ onError: vi.fn() }).onError?.(new Error(), undefined, undefined);
    expect(result.current.prendre()).toBe(true);
  });

  it("garde le même verrou d'un rendu à l'autre", () => {
    const { result, rerender } = renderHook(() => useVerrouGeste());
    const premier = result.current;
    premier.prendre();
    rerender();
    expect(result.current).toBe(premier);
    expect(result.current.prendre()).toBe(false);
  });
});
