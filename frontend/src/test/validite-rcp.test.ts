/** La validité de la RC pro se dérive de la seule date (fixtures 2099). */
import { describe, expect, it } from "vitest";

import { validiteRcp } from "@/lib/validite-rcp";

describe("la validité de la RC pro se dérive de la seule date", () => {
  const aujourdhui = new Date("2099-09-04T00:00:00");

  it("sans date : à faire", () => {
    expect(validiteRcp(null, aujourdhui).etat).toBe("a_faire");
  });

  it("expirée : à faire, la date est dite", () => {
    const v = validiteRcp("2099-09-01", aujourdhui);
    expect(v.etat).toBe("a_faire");
    expect(v.detail).toContain("Expirée depuis le");
  });

  it("sous soixante jours : en attention, avec la date d'expiration", () => {
    const v = validiteRcp("2099-10-15", aujourdhui);
    expect(v.etat).toBe("attention");
    expect(v.detail).toBe("Expire le 15/10/2099.");
  });

  it("au-delà : valide", () => {
    expect(validiteRcp("2100-06-01", aujourdhui).etat).toBe("ok");
  });
});
