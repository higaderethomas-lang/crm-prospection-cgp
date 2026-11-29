/**
 * Pas de texte gris d'exemple dans les fenêtres d'actifs (comme « Or,
 * Bitcoin, tableau... » des placements alternatifs). Un exemple gris se lit comme
 * une case remplie. Restent les indications de FORMAT (JJ/MM/AAAA, %, €), qui
 * disent comment saisir et non quoi.
 *
 * Gardé sur les sources des fenêtres d'actifs (patrimoine personnel et
 * professionnel) : un exemple revenu par un merge ou une copie se voit ici.
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { BlocPlacements, type LignePlacement } from "@/components/crm/BlocPlacements";

const RACINE = join(__dirname, "..");

/** Les sources des fenêtres d'actifs et de ce qu'elles montent. */
const FENETRES_D_ACTIFS = [
  "components/crm/BlocPlacements.tsx",
  "components/crm/DetailBien.tsx",
  "components/crm/CreditDuBien.tsx",
  "components/crm/FenetreCredit.tsx",
  "components/crm/LignesTitresAttribues.tsx",
  "components/crm/DetentionSociete.tsx",
  "components/crm/SyntheseGroupeSocietes.tsx",
  "components/crm/SocietesRattachees.tsx",
  "components/crm/AuditSociete.tsx",
  ...readdirSync(join(RACINE, "components/crm/patrimoine")).map((nom) => `components/crm/patrimoine/${nom}`),
];

/** Les indications de format permises, et rien d'autre. */
const FORMATS_PERMIS = new Set([
  "JJ/MM/AAAA", "AAAA", "%", "€", "€/an", "€/mois",
  // Le nom d'un détenteur hors du foyer, en saisie libre : dit le champ, pas un exemple.
  "Nom",
  // La date de clôture d'une société, jour et mois (« les dates, ça me va »).
  "31/12",
]);

/** Les expressions relues une à une : un placeholder calculé ne passe que s'il
 *  est ici (un `placeholder={placeholder}` transmis cachait les exemples des
 *  placements, passés en argument). */
const EXPRESSIONS_RELUES = new Set([
  // Un menu éteint dit pourquoi : un état, pas un exemple.
  'bien.regimeLocatif === "fonciers" || bien.regimeLocatif === "bic" ? undefined : "Après le mode de location"',
]);

/** Chaque `placeholder` : sa chaîne (`"..."`), ou son expression entière (`{...}`, accolades équilibrées). */
function placeholders(texte: string): string[] {
  return [...texte.matchAll(/placeholder=(?:"([^"]*)"|\{)/g)].map((m) => {
    if (m[1] !== undefined) return m[1];
    let profondeur = 1;
    let fin = m.index! + m[0].length;
    for (; fin < texte.length && profondeur > 0; fin += 1) {
      if (texte[fin] === "{") profondeur += 1;
      else if (texte[fin] === "}") profondeur -= 1;
    }
    return `{${texte.slice(m.index! + m[0].length, fin - 1).replace(/\s+/g, " ").trim()}}`;
  });
}

const permis = (p: string) => FORMATS_PERMIS.has(p) || (p.startsWith("{") && EXPRESSIONS_RELUES.has(p.slice(1, -1)));

describe("aucun exemple gris dans les fenêtres d'actifs", () => {
  it.each(FENETRES_D_ACTIFS)("%s : seulement des indications de format", (fichier) => {
    const texte = readFileSync(join(RACINE, fichier), "utf8");
    expect(placeholders(texte).filter((p) => !permis(p))).toEqual([]);
  });

  it("le lecteur de placeholders voit la chaîne et l'expression entière", () => {
    expect(placeholders(`<Input placeholder="Or, bitcoin" /> <X placeholder={a ? "B" : \`Société \${n}\`} />`))
      .toEqual(["Or, bitcoin", "{a ? \"B\" : `Société ${n}`}"]);
    expect(permis("{placeholder}")).toBe(false);
  });

  it.each([
    ["alternatifs", "Matières premières", "Désignation"],
    ["disponibilites", "Autre", "Précisez"],
    ["investie", "Autre", "Précisez"],
  ] as const)("%s, %s : le champ « %s » s'ouvre vide, sans exemple", (bloc, type, libelle) => {
    const ligne: LignePlacement & { attribution: string } = {
      type, etablissement: "", encours: "1000", dateOuverture: "", bloc, attribution: "Commun",
    };
    render(
      <BlocPlacements
        bloc={bloc} icone={null} placements={[ligne]} ouvert={{ rang: 0, neuf: false }}
        enNombre={(m) => Number(m) || 0} classeLigne={() => ""} detenteur={() => null} etiquette={() => null}
        surOuvrir={vi.fn()} surFermer={vi.fn()} surMaj={vi.fn()} surDupliquer={vi.fn()}
        surSupprimer={vi.fn()} surAjouter={vi.fn()} lectureSeule={false}
      />,
    );
    const champ = screen.getByText(libelle, { selector: "span" }).closest("label")!.querySelector("input")!;
    expect(champ.getAttribute("placeholder") ?? "").toBe("");
  });
});
