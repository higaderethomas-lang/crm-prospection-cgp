/**
 * LE DISPOSITIF DU BIEN LOCATIF CRÉE SA LIGNE DANS FISCALITÉ, pour éviter la
 * double saisie : le dispositif choisi sur le bien crée la ligne
 * correspondante (réduction ou déduction), montant proposé en grisé et
 * confirmé par le CGP.
 *
 * La ligne est PROPOSÉE tant que le CGP ne l'a pas confirmée : elle ne compte
 * ni dans l'impôt, ni dans la jauge des niches, ni au bilan imprimé. Confirmée,
 * elle devient une ligne enregistrée qui porte `remplace` = sa clé (même
 * mécanique que les loyers repris dans Revenus) ; la proposition disparaît.
 * La clé porte le dispositif : changer de dispositif sur le bien propose la
 * nouvelle ligne, l'ancienne confirmée reste à retirer à la main.
 *
 * Limite connue : le montant proposé suppose un engagement de 6 ans (Pinel,
 * Denormandie) ou 9 ans (Censi-Bouvard), le prix d'achat plafonné à
 * 300 000 € pour assiette, et les taux Pinel de l'année d'acquisition (12 %
 * jusqu'en 2022, 10,5 % en 2023, 9 % en 2024, rien après : Pinel fermé ; Pinel+
 * non distingué). Le
 * déficit foncier proposé est l'excédent des charges déductibles (régime
 * réel) sur les loyers, plafonné à 10 700 €, intérêts d'emprunt non
 * distingués. Malraux, Monuments historiques, Robien et Scellier : ligne
 * créée sans montant (travaux ou dispositif clos). Plafond : un repère, le
 * CGP corrige avant de confirmer. Évolution possible : durée d'engagement et montant des
 * travaux saisis sur le bien.
 */
import type { LigneDispositif } from "@/lib/bilan-fiscalite";
import { chargesSaisiesDuBien } from "@/lib/bilan-patrimoine";
import { regimesDesBiens, type LigneRevenu } from "@/lib/bilan-revenus";

type TypeDispositifFiscal = "deduction" | "reduction" | "credit";

/** Le bien, vu par cette règle. */
export type BienAvecDispositif = {
  description?: string; type?: string;
  regimeLocatif?: string; dispositifLocatif?: string;
  prixAchat?: string; dateAcquisition?: string;
  loyerAnnuel?: string; loyerMensuel?: string;
  regimeFiscalLoyers?: string; chargesDeductibles?: string;
};

export type LigneProposee = {
  /** `bien:<rang>:dispositif:<clé>`, posée en `remplace` sur la ligne confirmée. */
  cle: string;
  type: TypeDispositifFiscal;
  /** Le nom du dispositif dans la liste des dispositifs (ou saisie libre). */
  dispositif: string;
  /** Le bien d'où vient la ligne, pour le dire à l'écran. */
  bien: string;
  /** Le montant annuel proposé, absent quand rien ne permet de l'estimer. */
  montant?: number;
  anneeFin: string;
};

/** Le dispositif du bien : sa ligne dans Fiscalité. Absent : rien à créer
 *  (droit commun, LMNP, LMP : le régime des loyers, pas une niche). */
const CORRESPONDANCE: Record<string, { type: TypeDispositifFiscal; dispositif: string }> = {
  pinel: { type: "reduction", dispositif: "Pinel" },
  denormandie: { type: "reduction", dispositif: "Denormandie" },
  malraux: { type: "reduction", dispositif: "Malraux" },
  censi_bouvard: { type: "reduction", dispositif: "Censi-Bouvard" },
  scellier: { type: "reduction", dispositif: "Scellier" },
  robien: { type: "deduction", dispositif: "Robien" },
  monuments_historiques: { type: "deduction", dispositif: "Monuments historiques" },
  deficit_foncier: { type: "deduction", dispositif: "Déficit foncier" },
};

const PLAFOND_ASSIETTE_EUROS = 300_000;
const PLAFOND_DEFICIT_FONCIER_EUROS = 10_700;

function anneeDe(date: string | undefined): number | undefined {
  const trouve = /(\d{4})/.exec(date ?? "");
  return trouve ? Number(trouve[1]) : undefined;
}

/** Le taux Pinel sur 6 ans, selon l'année d'acquisition ; aucun après 2024 (dispositif
 *  fermé le 2024-12-31 : pas de montant proposé, le CGP saisit). */
function tauxPinel6Ans(annee: number | undefined): number | undefined {
  if (annee !== undefined && annee > 2024) return undefined;
  if (annee === 2023) return 0.105;
  if (annee === 2024) return 0.09;
  return 0.12;
}

/** `regime` : celui qui s'applique au bien (`regimesDesBiens`), le régime
 *  choisi à défaut. */
export function ligneProposeeDuBien(
  bien: BienAvecDispositif, rang: number, enNombre: (montant: string) => number,
  regime: string | undefined = bien.regimeFiscalLoyers,
): LigneProposee | null {
  const cleDispositif = bien.dispositifLocatif ?? "";
  const correspondance = CORRESPONDANCE[cleDispositif];
  if (!correspondance) return null;
  const acquisition = anneeDe(bien.dateAcquisition);
  const assiette = Math.min(enNombre(bien.prixAchat ?? ""), PLAFOND_ASSIETTE_EUROS);
  let montant: number | undefined;
  let duree: number | undefined;
  const taux = cleDispositif === "pinel" ? tauxPinel6Ans(acquisition) : 0.12;
  if ((cleDispositif === "pinel" || cleDispositif === "denormandie") && assiette > 0 && taux !== undefined) {
    duree = 6;
    montant = assiette * taux / duree;
  } else if (cleDispositif === "censi_bouvard" && assiette > 0) {
    duree = 9;
    montant = assiette * 0.11 / duree;
  } else if (cleDispositif === "deficit_foncier" && regime === "reel") {
    /* Au réel choisi ou DE DROIT (loyers du foyer au-dessus du
       micro-foncier), comme le revenu du bien qui en déduit les charges. */
    const loyers = enNombre(bien.loyerAnnuel ?? "") || 12 * enNombre(bien.loyerMensuel ?? "");
    const deficit = chargesSaisiesDuBien(bien, enNombre) - loyers;
    if (deficit > 0) montant = Math.min(deficit, PLAFOND_DEFICIT_FONCIER_EUROS);
  }
  return {
    cle: `bien:${rang}:dispositif:${cleDispositif}`,
    ...correspondance,
    bien: (bien.description || bien.type || "Bien locatif").trim(),
    montant: montant !== undefined ? Math.round(montant) : undefined,
    anneeFin: duree !== undefined && acquisition !== undefined ? String(acquisition + duree) : "",
  };
}

/** Les lignes proposées par les biens, moins celles déjà confirmées.
 *  `saisies` : les lignes de revenu saisies (parts de SCPI), qui comptent
 *  dans le seuil du micro-foncier. */
export function lignesProposeesDesBiens(
  biens: BienAvecDispositif[], confirmees: LigneDispositif[], enNombre: (montant: string) => number,
  saisies: LigneRevenu[] = [],
): LigneProposee[] {
  const deja = new Set(confirmees.map((l) => l.remplace).filter(Boolean));
  const regimes = regimesDesBiens(
    biens.map((b) => ({ ...b, regimeFiscalLoyers: b.regimeFiscalLoyers === "micro" || b.regimeFiscalLoyers === "reel" ? b.regimeFiscalLoyers : "" })),
    saisies,
  );
  return biens
    .map((bien, rang) => ligneProposeeDuBien(bien, rang, enNombre, regimes[rang]))
    .filter((l): l is LigneProposee => l !== null && !deja.has(l.cle));
}

/** Les dispositifs fiscaux EN PLACE, pour le constat « fiscalité non
 *  optimisée » (TMI de 30 % ou plus et aucun dispositif) : les
 *  lignes de l'étiquette Fiscalité, celles reprises de Charges (dons, emploi à
 *  domicile), et le dispositif d'un bien locatif même pas encore confirmé. */
export function dispositifsEnPlace(
  lignes: LigneDispositif[], biens: BienAvecDispositif[], repris: string[],
): string[] {
  const noms = [
    ...lignes.map((l) => l.dispositif.trim()).filter((d) => d !== "" && d !== "Autre"),
    ...repris,
    ...biens.map((b) => CORRESPONDANCE[b.dispositifLocatif ?? ""]?.dispositif).filter((d): d is string => Boolean(d)),
  ];
  return [...new Set(noms)];
}
