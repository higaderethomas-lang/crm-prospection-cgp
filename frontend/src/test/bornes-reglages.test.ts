import { describe, expect, it } from "vitest";
import { noteHorsBornes } from "@/lib/bornes";

describe("noteHorsBornes", () => {
  it("se tait dans les bornes et sur une case vide", () => {
    expect(noteHorsBornes("2.5", 0, 10)).toBeUndefined();
    expect(noteHorsBornes("", 0, 10)).toBeUndefined();
    expect(noteHorsBornes(undefined, 0, 10)).toBeUndefined();
  });
  it("dit les bornes, à la française, dès qu'on en sort", () => {
    expect(noteHorsBornes("12", 0, 10)).toBe("Entre 0 et 10.");
    expect(noteHorsBornes("-1", 0.5, 7.5)).toBe("Entre 0,5 et 7,5.");
    expect(noteHorsBornes("-1", 0, null)).toBe("Au moins 0.");
  });
});
