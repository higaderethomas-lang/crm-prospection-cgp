/**
 * Le document d'entrée en relation (DER), mis en page côté serveur
 * (`services/rapports/der.py`).
 *
 * MÊME PATRON QUE LE BILAN (`lib/api-bilan.ts`) : le serveur compose, et
 * l'écran affiche le HTML tel quel. Pas de liste de « ce qui manque » ici -
 * le DER n'en porte pas (contrairement au bilan) : sa matière est la fiche
 * du CABINET, qui se corrige entièrement ailleurs (Mon cabinet), et les
 * objectifs du client, facultatifs. La seule garde est celle du cabinet
 * incomplet, en 409 (`cabinet_incomplet`, `details.manquants`).
 */
import { requete } from "@/lib/api-core";

export function apercuDuDER(personneId: string): Promise<{ contenu_html: string }> {
  return requete<{ contenu_html: string }>(`/personnes/${personneId}/der/apercu`);
}
