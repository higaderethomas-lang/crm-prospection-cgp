import { requete } from "@/lib/api-core";

export type ParcoursDeVente = { etape: string | null; statut: string | null; date_prochain_rdv: string | null };

/** L'étape du parcours de vente et le prochain rendez-vous, pour le badge de la fiche. */
export function parcoursDeVente(personneId: string): Promise<ParcoursDeVente> {
  return requete<ParcoursDeVente>(`/personnes/${personneId}/parcours-vente`);
}
