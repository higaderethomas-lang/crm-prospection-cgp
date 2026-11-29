/**
 * Les moyens d'investissement, Monsieur · Madame · « Total foyer ». Le
 * total est calculé (Monsieur + Madame) mais reste modifiable : une
 * saisie à la main prime tant qu'on ne l'efface pas (champ vidé = retour à
 * l'addition) ; si les deux personnes sont vides, le CGP saisit directement
 * le total.
 *
 * Le stockage (JSON de la fiche, aucune migration) :
 * - capacité d'épargne mensuelle : `effortEpargneMensuelPersonne1` /
 *   `…Personne2` (inchangées), le total saisi dans une clé nouvelle,
 *   `effortEpargneMensuelFoyer`. La case commune d'avant,
 *   `effortEpargneMensuel` (le « Commun » d'avant, la case unique
 *   d'une personne seule), reste dans l'addition :
 *   aucun total d'avant ne change ;
 * - enveloppe confiée : `epargneDisponibleInvestir` (le montant du foyer,
 *   déjà lu par le bilan imprimé et le support R1) DEVIENT le total saisi ;
 *   `epargneDisponibleInvestirPersonne1` / `…Personne2` s'ajoutent. Une
 *   fiche d'avant n'a que le montant du foyer : il reste le total.
 *
 * Les positions sont celles des montants à trois cases (lues contre le
 * porteur du bilan). « 0 » saisi est une réponse ; rien de saisi : `null`.
 * Un montant négatif (donnée d'avant, import) se lit
 * comme une case vide, partout : écran, imprimé, support R1, base client ;
 * la saisie refuse le signe moins.
 * Jumelle serveur : `services/moyens_investissement.py`.
 */
export const CLES_CAPACITE = {
  personne1: "effortEpargneMensuelPersonne1",
  personne2: "effortEpargneMensuelPersonne2",
  foyer: "effortEpargneMensuelFoyer",
  /** La case commune d'avant, comptée dans l'addition. */
  ancienne: "effortEpargneMensuel",
} as const;

export const CLES_ENVELOPPE = {
  personne1: "epargneDisponibleInvestirPersonne1",
  personne2: "epargneDisponibleInvestirPersonne2",
  foyer: "epargneDisponibleInvestir",
} as const;

type Fiche = Record<string, unknown>;

const renseigne = (valeur: unknown) => String(valeur ?? "").trim() !== "";

/** La valeur d'une case, `null` si elle est vide ou négative. */
export function caseLue(valeur: unknown, enNombre: (montant: string) => number): number | null {
  if (!renseigne(valeur)) return null;
  const montant = enNombre(String(valeur));
  // « -0 » est zéro, pas un négatif (+ 0 : jamais « -0 » à l'écran).
  return montant < 0 ? null : montant + 0;
}

export interface MoyenDuFoyer {
  /** Monsieur + Madame (+ la case commune d'avant), `null` si rien n'y est saisi. */
  addition: number | null;
  /** Le total saisi à la main, `null` s'il est vide. */
  manuel: number | null;
  /** Ce qui fait foi partout (écran, imprimé, support R1, base client). */
  total: number | null;
  /** La case commune d'avant, quand elle porte un montant (capacité seulement). */
  ancienne: number | null;
}

function moyen(fiche: Fiche, cles: readonly string[], foyer: string, ancienne: string | null,
  enNombre: (montant: string) => number): MoyenDuFoyer {
  const lu = (cle: string) => caseLue(fiche[cle], enNombre);
  const addition = cles.some((cle) => lu(cle) !== null)
    ? cles.reduce((somme, cle) => somme + (lu(cle) ?? 0), 0) : null;
  const manuel = lu(foyer);
  return {
    addition,
    manuel,
    total: manuel ?? addition,
    ancienne: ancienne !== null ? lu(ancienne) : null,
  };
}

/** La capacité d'épargne mensuelle du foyer (€/mois). */
export function capaciteDuFoyer(fiche: Fiche, enNombre: (montant: string) => number): MoyenDuFoyer {
  return moyen(
    fiche, [CLES_CAPACITE.personne1, CLES_CAPACITE.personne2, CLES_CAPACITE.ancienne],
    CLES_CAPACITE.foyer, CLES_CAPACITE.ancienne, enNombre,
  );
}

/** L'enveloppe que le client confie pour la préconisation (€). */
export function enveloppeDuFoyer(fiche: Fiche, enNombre: (montant: string) => number): MoyenDuFoyer {
  return moyen(fiche, [CLES_ENVELOPPE.personne1, CLES_ENVELOPPE.personne2], CLES_ENVELOPPE.foyer, null, enNombre);
}
