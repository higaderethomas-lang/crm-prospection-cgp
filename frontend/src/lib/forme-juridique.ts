/* La forme juridique d'une société lue pour le menu : le calcul pur, hors
   du composant. */
import { FORME_JURIDIQUE_AUTRE, FORMES_JURIDIQUES_SOCIETE } from "@/components/societe/donnees";

/* Le mot « Autre » ne se stocke jamais : « Autre » choisi et rien tapé
   laisse la case vide (en-tête, schéma du groupe et « Remplir depuis le
   registre » la lisent vide). Le champ libre ouvert vit dans le composant. */
export type FormeLue = {
  /** Le choix du menu : une forme de la liste, « Autre », ou "" (rien). */
  choix: string;
  /** Le texte du champ libre quand le choix est « Autre » (vide s'il n'est
   *  pas encore saisi), null sinon. */
  precision: string | null;
};

/** La forme de la liste que la valeur désigne, casse et espaces ignorés
 *  (« sarl » se lit SARL), ou null. */
function formeDuMenu(valeur: string): string | null {
  const cle = valeur.trim().toLowerCase();
  return FORMES_JURIDIQUES_SOCIETE.find((f) => f.toLowerCase() === cle) ?? null;
}

/** Ce que le menu montre pour une valeur stockée. Une valeur hors liste (saisie
 *  libre d'avant, forme précise du registre) se lit « Autre » et son texte :
 *  rien n'est réécrit tant que le conseiller n'y touche pas. `autreOuvert` :
 *  « Autre » vient d'être choisi, et le champ libre reste ouvert même si le
 *  texte tapé ressemble à une forme de la liste. */
export function lireFormeJuridique(valeur: string | undefined, autreOuvert = false): FormeLue {
  const texte = valeur ?? "";
  if (autreOuvert) return { choix: FORME_JURIDIQUE_AUTRE, precision: texte };
  if (texte.trim() === "") return { choix: "", precision: null };
  const forme = formeDuMenu(texte);
  if (forme) return { choix: forme, precision: null };
  return { choix: FORME_JURIDIQUE_AUTRE, precision: texte };
}
