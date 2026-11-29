/**
 * Zone « saisie » : ce que l'écran lit d'un montant tapé doit valoir ce que
 * le serveur en lit (`services/montants.depuis_saisie`). Jumelle de
 * `backend/tests/test_saisie_ecran_base_imprime.py::test_montant_serveur_egal_montant_ecran`.
 *
 * « 60 000 € » ne doit pas valoir 60 000 à l'écran et 0 au bilan imprimé.
 * La règle commune est celle de `parseFloat` : le plus long début qui est
 * un nombre. « 500 € » vaut 500 des deux côtés ; un chiffre arabe ou pleine
 * chasse vaut 0 des deux côtés (`\d` de Python le lirait 3).
 */
import { describe, expect, it } from "vitest";
import { montantEnNombre } from "@/lib/formats";

const CAS: [string, number][] = [
  ["1 234,56", 1234.56], ["1 234,56", 1234.56], ["1 234,56", 1234.56],
  ["1.234,56", 1234.56], ["1,234.56", 1234.56], ["1234.56", 1234.56],
  ["1.234", 1.234], ["1,234", 1.234], ["-500", -500], ["+500", 500],
  ["12 000,", 12000], [",5", 0.5], ["1 2 3", 123], ["1 000 000", 1e6],
  ["1.000.000", 1e6], ["1,000,000", 1e6], ["  42  ", 42], ["4 2,5", 42.5],
  ["007", 7], ["1e3", 0], ["abc", 0], ["−500", 0], ["(500)", 0],
  ["500 €", 500], ["500€", 500], ["1 000 €/mois", 1000], ["5 %", 5], ["1_000", 1],
  ["10k", 10], ["1,5,5", 1.5], ["1'234", 1], ["٣", 0], ["１２３", 0],
  // Le « + » de tête n'empêche pas de lire les milliers
  // (sans cela le serveur lirait 1 234 567, l'écran 1,234).
  ["+1.234.567", 1234567], ["+1.234,56", 1234.56], ["+1,234.56", 1234.56],
  ["+1,234,567", 1234567], ["-1.234,56", -1234.56],
];

describe("un montant tapé vaut pareil à l'écran et au serveur", () => {
  it.each(CAS)("%j -> %d", (saisie, attendu) => {
    expect(montantEnNombre(saisie)).toBeCloseTo(attendu, 9);
  });
});
