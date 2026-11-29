/**
 * Le calendrier (Choisir une date de la modale d'avancement, plage
 * personnalisée) s'afficherait en anglais ("August 2026", "Su Mo Tu") dans
 * une application entièrement française : react-day-picker sans `locale`
 * retombe sur l'anglais.
 * Le composant partagé `ui/calendar` porte désormais la locale française
 * par défaut, surchargeable par prop comme le reste.
 */
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { Calendar } from "@/components/ui/calendar";

describe("Calendar (ui/calendar)", () => {
  it("affiche les mois en français par défaut", () => {
    render(<Calendar month={new Date(2026, 7, 1)} />);
    expect(screen.getByText(/août 2026/i)).toBeTruthy();
    expect(screen.queryByText(/August/)).toBeNull();
  });

  it("affiche les jours de la semaine en français, lundi en tête", () => {
    render(<Calendar month={new Date(2026, 7, 1)} />);
    // react-day-picker rend les entêtes de colonnes avec le nom complet du
    // jour en aria-label : le premier doit être lundi (weekStartsOn de la
    // locale fr), pas dimanche comme en anglais.
    const entetes = screen.getAllByRole("columnheader");
    expect(entetes.length).toBe(7);
    expect(entetes[0].textContent?.toLowerCase()).toContain("lu");
    expect(screen.queryByText(/^Su$/)).toBeNull();
  });
});
