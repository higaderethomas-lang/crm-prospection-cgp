/**
 * Les règles de la fenêtre d'un revenu et de sa ligne compacte, hors composant
 * (`FenetreRevenu`, `BlocRevenus`).
 */
import { abattement, estRenseigne, type LigneRevenu, type ParametresBilan } from "@/lib/bilan-revenus";

export const DIVERS = "divers";
/** Le revenu détenu à deux se dit « Commun ». */
export const LIBELLE_COMMUN = "Commun";

/** Les micro-régimes que l'appli nomme déjà ainsi (ligne d'un loyer,
 *  imprimé : « Micro-foncier (30 %) »). */
const MICRO_NOMMES: Record<string, string> = { micro_foncier: "Micro-foncier", micro_bic: "Micro-BIC" };

/** Le libellé du régime d'un revenu saisi : celui du menu de la fenêtre, celui
 *  de la colonne « Régime » de la liste. Jumeau de `_regime_de_la_ligne`
 *  (`services/rapports/bilan.py`). */
export function libelleRegime(ligne: LigneRevenu, parametres: ParametresBilan | undefined): string {
  const mode = ligne.abattement || "auto";
  if (mode === "frais_reels") return "Frais réels";
  if (mode === "aucun") return "Aucun";
  // L'abattement de la ligne telle qu'elle est (« auto », ou « forfaitaire » d'un
  // droit d'auteur), comme le calcul et l'imprimé.
  const calcul = parametres ? abattement(ligne, parametres) : null;
  const taux = calcul?.taux_pct ?? null;
  const micro = calcul?.methode === "micro" ? MICRO_NOMMES[ligne.regime ?? ""] : undefined;
  // Un taux nul ne se dit pas, comme à l'imprimé (`if taux`).
  if (micro && taux) return `${micro} (${taux} %)`;
  return taux ? `Abattement ${taux} %` : "Abattement";
}

/** Catégorie et montant renseignés, sinon rien ne s'enregistre. */
export function revenuEnregistrable(ligne: LigneRevenu): boolean {
  return ligne.categorie.trim() !== "" && estRenseigne(ligne.montant_net);
}
