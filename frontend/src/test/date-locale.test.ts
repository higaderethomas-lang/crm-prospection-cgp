/**
 * "Aujourd'hui" ne se dérive jamais via `toISOString()` (UTC) : un seul
 * helper partagé, en heure locale.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { isoAujourdhui, isoDepuisDate } from "@/lib/date-locale";

describe("isoAujourdhui", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("retourne YYYY-MM-DD", () => {
    expect(isoAujourdhui()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("lit le calendrier local, pas l'UTC : 23h30 UTC le 1er janvier n'est déjà plus le 1er dans un fuseau à l'est d'UTC (`toISOString()` s'y tromperait)", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-01-01T23:30:00Z"));

    const local = new Date();
    const attenduLocal = `${local.getFullYear()}-${String(local.getMonth() + 1).padStart(2, "0")}-${String(local.getDate()).padStart(2, "0")}`;

    expect(isoAujourdhui()).toBe(attenduLocal);
  });

  // Le test ci-dessus ne distingue pas le
  // correctif du bug sur un poste ou une CI en UTC (heure locale = UTC, les
  // deux calculs coïncident). Celui-ci ne dépend d'aucun fuseau : il vérifie
  // directement que l'implémentation ne passe jamais par toISOString().
  it("ne passe jamais par toISOString() (garde indépendante du fuseau)", () => {
    const espionToISOString = vi.spyOn(Date.prototype, "toISOString");
    isoAujourdhui();
    expect(espionToISOString).not.toHaveBeenCalled();
    espionToISOString.mockRestore();
  });
});

/* La composition de l'ISO local vit ici, point de vérité unique :
   formats.ts et isoAujourdhui s'en servent. */
describe("isoDepuisDate", () => {
  it("compose YYYY-MM-DD depuis les composantes locales, zéros compris", () => {
    expect(isoDepuisDate(new Date(2026, 7, 14))).toBe("2026-08-14");
    expect(isoDepuisDate(new Date(2026, 0, 5))).toBe("2026-01-05");
  });

  it("ne passe jamais par toISOString()", () => {
    const espionToISOString = vi.spyOn(Date.prototype, "toISOString");
    isoDepuisDate(new Date(2026, 7, 14));
    expect(espionToISOString).not.toHaveBeenCalled();
    espionToISOString.mockRestore();
  });
});
