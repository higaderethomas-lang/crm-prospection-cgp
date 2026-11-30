/**
 * Fabriques partagées des tests.
 */
import type { DocumentGenere } from "@/lib/api-reglementaire";
import { montantGroupe } from "@/lib/formats";

/**
 * Le montant tel qu'une case du CRM le montre, dans la forme que Testing
 * Library compare : les cases groupent les milliers avec l'espace insécable
 * ÉTROIT d'`Intl`, et `getByDisplayValue` normalise tout blanc en espace
 * ordinaire avant de comparer. Un test qui écrirait la valeur groupée à la
 * main chercherait donc un texte introuvable.
 */
export function montantAffiche(montant: string): string {
  return montantGroupe(montant).replace(/\s/g, " ");
}

/**
 * Le volet signature d'un `DocumentGenere`, à vide.
 * Sans valeur partagée, chaque champ ajouté au cycle de signature casserait
 * une copie par fichier de test.
 */
export const SANS_SIGNATURE = {
  date_limite_signature: null,
  signataires: [],
  nb_signes: 0,
  nb_signataires: 0,
  en_retard: false,
} satisfies Pick<
  DocumentGenere,
  | "date_limite_signature"
  | "signataires"
  | "nb_signes"
  | "nb_signataires"
  | "en_retard"
>;
