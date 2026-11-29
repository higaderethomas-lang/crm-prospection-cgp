/**
 * Fabriques partagées des tests.
 */
import type { DocumentGenere } from "@/lib/api-reglementaire";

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
