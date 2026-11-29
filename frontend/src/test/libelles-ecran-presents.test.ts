/**
 * Garde des libellés de l'écran : chaque libellé attendu reste dans le code
 * source de son composant. Test table-driven : un libellé qui disparaît, ou
 * un libellé retiré qui revient, rend la ligne rouge.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(process.cwd(), "src");
const lire = (chemin: string): string => readFileSync(join(SRC, chemin), "utf8");

type Cas = { demande: string; fichier: string; present?: string[]; absent?: string[] };

const CAS: Cas[] = [
  { demande: "Passer en prospect", fichier: "components/crm/PasserEnProspect.tsx", present: ["Passer en prospect"] },
  { demande: "Passer en prospect : étapes R0 R1 R2 seulement", fichier: "components/crm/PasserEnProspect.tsx", absent: ["R-1 ·"] },
  // Le total passe en tête du bloc, la ligne « Total » part.
  { demande: "total des disponibilités", fichier: "pages/FicheClient.tsx", present: ["Épargne de précaution souhaitée"], absent: ["Total des disponibilités bancaires"] },
  { demande: "montant selon l'objectif", fichier: "lib/objectifs.ts", present: ["OBJECTIFS_SANS_MONTANT", "OBJECTIFS_MONTANT_MENSUEL", "Percevoir des revenus complémentaires"] },
  { demande: "unité dans la case", fichier: "components/commun/ChampMontant.tsx", present: ["uniteDuLibelle"] },
  { demande: "Revenus du foyer", fichier: "pages/FicheClient.tsx", present: ["Revenus du foyer"] },
  { demande: "escalier du barème", fichier: "components/crm/EscalierBareme.tsx", present: ["Revenu imposable par tranche du barème", "Estimation indicative"] },
  { demande: "IFI et CEHR sur la ligne du titre", fichier: "pages/FicheClient.tsx", present: ["Assujetti à l'IFI", "Contribution sur les hauts revenus"] },
  // La retraite, un bloc à elle (`BlocRetraite`), titre de carte.
  { demande: "pension dans Revenus", fichier: "components/crm/BlocRetraite.tsx", present: ["Pension de retraite estimée de"] },
  { demande: "âge de départ et pension, une ligne par personne", fichier: "components/crm/BlocRetraite.tsx", present: ["Âge de départ à la retraite de", "Retraite\n        </CardTitle>"] },
  { demande: "Placement de trésorerie en tête", fichier: "lib/objectifs.ts", present: ["\"Placement de trésorerie\","] },
  { demande: "Patrimoine professionnel", fichier: "pages/FicheClient.tsx", present: ["Patrimoine professionnel"] },
  { demande: "plus de mode confidentiel", fichier: "pages/FicheClient.tsx", absent: ["modeConfidentiel", "Mode confidentiel"] },
  { demande: "plus de mode confidentiel (badges)", fichier: "components/crm/BadgesPilotageCgp.tsx", absent: ["Mode confidentiel"] },
  /* Pas de bloc « Disponibilités mobilisables » ni d'épargne à réorienter. */
  { demande: "précaution calibrée et moyens d'investissement dans les Objectifs", fichier: "pages/FicheClient.tsx", present: ["Épargne de précaution calibrée avec le client", "Moyens d'investissement"] },
  // La complétude du bilan passe dans la phrase d'état de sa ligne.
  { demande: "complétude du bilan en conformité", fichier: "components/crm/DocumentsConformiteClient.tsx", present: ["Complété à", "\"manquent\""] },
  { demande: "Reporter un rendez-vous", fichier: "components/crm/RendezVousSection.tsx", present: ["Reporter"] },
  { demande: "Tableau de suivi : filtres de périmètre", fichier: "components/crm/BarreFiltresEquipe.tsx", present: ["Tous les réseaux", "Tous les cabinets"] },
];

describe("libellés attendus dans le code de l'écran", () => {
  it.each(CAS)("$demande", ({ fichier, present = [], absent = [] }) => {
    const chemin = join(SRC, fichier);
    expect(existsSync(chemin), `${fichier} existe`).toBe(true);
    const texte = lire(fichier);
    for (const attendu of present) expect(texte, `« ${attendu} » dans ${fichier}`).toContain(attendu);
    for (const interdit of absent) expect(texte, `« ${interdit} » hors de ${fichier}`).not.toContain(interdit);
  });
});

describe("modules retirés restés absents", () => {
  it.each([
    ["lib/impot-cascade.ts", "calcul de l'impôt"],
    ["lib/synthese-leviers.ts", "synthèse des leviers"],
    ["components/crm/BlocDonations.tsx", "donations de l'état civil"],
    ["components/crm/TableauDeBordBilan.tsx", "tableau de bord du bilan"],
  ])("%s absent (%s)", (fichier) => {
    expect(existsSync(join(SRC, fichier))).toBe(false);
  });
});

describe("règles d'écriture des libellés", () => {
  it.each(CAS.map((c) => c.fichier).filter((f, i, a) => a.indexOf(f) === i && f.startsWith("components") || f.startsWith("pages")))(
    "%s sans tiret cadratin ni demi-cadratin dans les chaînes affichées",
    (fichier) => {
      const lignes = lire(fichier).split("\n").filter((l) => /["'`>]/.test(l) && !/^\s*(\/\/|\*|\/\*)/.test(l));
      const fautives = lignes.filter((l) => /[\u2013\u2014]/.test(l));
      expect(fautives).toEqual([]);
    },
  );
});
