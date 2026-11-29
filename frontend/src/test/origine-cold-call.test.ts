/**
 * L'origine `cold_call` s'affiche « Cold call » partout.
 */
import { describe, expect, it } from "vitest";

import { LIBELLES_ORIGINE } from "@/lib/api-types";

describe("LIBELLES_ORIGINE", () => {
  it("la valeur cold_call se lit « Cold call »", () => {
    expect(LIBELLES_ORIGINE.cold_call).toBe("Cold call");
  });
});
