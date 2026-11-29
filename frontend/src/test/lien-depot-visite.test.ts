/**
 * Heuristique du badge « N pièces reçues » : mémoire de visite
 * locale par personne, comparaison de dates ISO, jamais de drapeau « lu ».
 */
import { beforeEach, describe, expect, it } from "vitest";

import {
  consignerVisiteFiche,
  lireVisiteFiche,
  nouvellesPiecesDepuis,
} from "@/lib/lien-depot-visite";

beforeEach(() => {
  window.localStorage.clear();
});

describe("mémoire de visite", () => {
  it("nulle en première visite, puis rend ce qui a été consigné, par personne", () => {
    expect(lireVisiteFiche("p1")).toBeNull();

    consignerVisiteFiche("p1", "2026-08-14T09:00:00Z");
    expect(lireVisiteFiche("p1")).toBe("2026-08-14T09:00:00Z");
    // La visite de p1 ne déteint pas sur p2.
    expect(lireVisiteFiche("p2")).toBeNull();
  });
});

describe("nouvellesPiecesDepuis", () => {
  it("aucune pièce reçue : jamais de badge", () => {
    expect(nouvellesPiecesDepuis(null, null)).toBe(false);
    expect(nouvellesPiecesDepuis(undefined, "2026-08-14T09:00:00Z")).toBe(false);
  });

  it("première visite (aucune mémoire) : badge dès qu'une pièce existe", () => {
    expect(nouvellesPiecesDepuis("2026-08-13T10:00:00Z", null)).toBe(true);
  });

  it("pièce arrivée après la visite précédente : badge ; avant : pas de badge", () => {
    expect(
      nouvellesPiecesDepuis("2026-08-14T10:00:00Z", "2026-08-14T09:00:00Z"),
    ).toBe(true);
    expect(
      nouvellesPiecesDepuis("2026-08-14T08:00:00Z", "2026-08-14T09:00:00Z"),
    ).toBe(false);
  });

  it("compare des dates, jamais des chaînes : « +00:00 » et « Z » se comparent juste", () => {
    // La comparaison lexicographique de deux formats ISO différents
    // fausserait le badge.
    expect(
      nouvellesPiecesDepuis("2026-08-14T10:00:00+00:00", "2026-08-14T09:00:00.000Z"),
    ).toBe(true);
    expect(
      nouvellesPiecesDepuis("2026-08-14T08:00:00+00:00", "2026-08-14T09:00:00.000Z"),
    ).toBe(false);
    // Fuseau non UTC : même instant comparé juste.
    expect(
      nouvellesPiecesDepuis("2026-08-14T11:00:00+02:00", "2026-08-14T09:30:00Z"),
    ).toBe(false);
  });

  it("horodatage illisible : jamais un badge sur du bruit", () => {
    expect(nouvellesPiecesDepuis("pas-une-date", "2026-08-14T09:00:00Z")).toBe(false);
  });
});
