/**
 * L'élision « de » / « d' » devant un nom, côté écran.
 *
 * Rejoue `tools/cas-elisions.json` contre `lib/noms.deNom` ; le serveur
 * rejoue les mêmes cas contre `rapports.formats.de`
 * (`backend/tests/test_cas_elisions_partages.py`).
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

import { deNom } from "@/lib/noms";

const ICI = path.dirname(fileURLToPath(import.meta.url));
const FICHIER_CAS = path.resolve(ICI, "./corpus/cas-elisions.json");
const CAS: { nom: string; attendu: string }[] = JSON.parse(
  readFileSync(FICHIER_CAS, "utf-8"),
).cas;

describe("deNom suit les cas partagés avec le serveur", () => {
  it.each(CAS)("$nom", ({ nom, attendu }) => {
    expect(deNom(nom)).toBe(attendu);
  });
});
