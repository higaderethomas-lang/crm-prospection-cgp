/**
 * La liste des manquants mène à chaque champ indispensable encore vide.
 *
 * Pas de surlignage permanent : le bilan se remplit devant le client, un champ
 * vide ne se teinte pas. Ce qui manque se lit sur la jauge du menu et sur la
 * ligne « Bilan patrimonial complet » de la conformité client.
 *
 * La LISTE des indispensables est celle de `completudeBilan`
 * (`lib/completude-bilan.ts`), seule définition : chacun y porte une `cle`. Ici
 * ne vit que la CIBLE à l'écran : un champ (`Field champ=...`), une case
 * « Aucun » ou un bloc (`CibleChamp`) porte `data-champ-bilan`, que le lien
 * rejoint. Sans contexte (`false`, valeur par défaut : fiche société), rien
 * ne se désigne.
 */
import { createContext, useContext } from "react";

export const CiblesBilanContext = createContext(false);

/** L'attribut qui désigne un champ indispensable, pour que le lien le rejoigne. */
export function useCibleChamp(cle: string | undefined): Record<string, string> {
  const actif = useContext(CiblesBilanContext);
  return cle && actif ? { "data-champ-bilan": cle } : {};
}

/** Un bloc entier tenu pour un champ indispensable (« au moins un objectif »). */
export function CibleChamp({ cle, children }: { cle: string; children: React.ReactNode }) {
  return <div {...useCibleChamp(cle)}>{children}</div>;
}

/** Amène le champ à l'écran et y pose le curseur. `false` s'il n'est pas affiché.
 *  Les clés sont celles de `completudeBilan`, des identifiants sans guillemet. */
export function focaliserChamp(cle: string, racine: ParentNode = document): boolean {
  const cible = racine.querySelector<HTMLElement>(`[data-champ-bilan="${cle}"]`);
  if (!cible) return false;
  const sansMouvement = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  cible.scrollIntoView?.({ block: "center", behavior: sansMouvement ? "auto" : "smooth" });
  const saisissables = Array.from(cible.querySelectorAll<HTMLElement>(
    'input:not([type="hidden"]):not([disabled]), textarea:not([disabled]), button:not([disabled]), [role="combobox"], [tabindex]:not([tabindex="-1"])',
  ));
  // Le premier champ encore vide d'un groupe (adresse, code postal, ville), sinon le premier.
  const vide = saisissables.find((el) => (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) && el.value.trim() === "");
  (vide ?? saisissables[0] ?? cible).focus({ preventScroll: true });
  return true;
}
