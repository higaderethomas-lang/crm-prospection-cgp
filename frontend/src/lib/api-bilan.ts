/**
 * Le référentiel et les hypothèses du bilan patrimonial.
 *
 * Un seul appel pour le vocabulaire fermé (catégories fiscales, régimes,
 * périodicités) et les paramètres du cabinet (taux, seuils, hypothèses de
 * projection). L'écran ne recopie ni l'un ni l'autre : deux jeux de règles
 * qui cohabitent, c'est un bilan qui dit deux choses selon l'écran qui le
 * regarde.
 */
import { requete } from "@/lib/api-core";
import type { ReferentielBilan } from "@/lib/bilan-revenus";

export function lireReferentielBilan(): Promise<ReferentielBilan> {
  return requete<ReferentielBilan>("/referentiel/bilan");
}

/** Le bilan MIS EN PAGE tel qu'il sortira, plus ce qui lui manque encore.
 *
 *  C'est le serveur qui compose (`services/rapports/bilan.py`) et l'écran
 *  qui affiche son HTML tel quel, dans une iframe isolée : ce n'est pas une
 *  imitation de la mise en page, c'est elle. Refaire le document en React
 *  donnerait deux documents qui divergent au premier ajustement.
 *
 *  UNE LECTURE, PAS UN GESTE : rien n'est créé côté serveur. Le bloc « ce
 *  qui reste à compléter » ne paraît QUE là (côté conseiller seulement) ;
 *  le document remis au client ne montre pas ses trous. */
/** Un bloc du bilan que personne n'a rempli. La CLÉ, et pas seulement le
 *  libellé : l'atelier ouvre l'éditeur du bloc, il lui faut de quoi le
 *  désigner. */
export interface ManqueBilan {
  cle: string;
  libelle: string;
}

export function apercuDuBilan(
  personneId: string,
): Promise<{ contenu_html: string; manques: ManqueBilan[] }> {
  return requete<{ contenu_html: string; manques: ManqueBilan[] }>(
    `/personnes/${personneId}/bilan-patrimonial/apercu`,
  );
}

/* Le PDF d'aperçu (`/bilan-patrimonial/apercu.pdf`) n'a pas de bouton :
   il s'ouvrirait dans un onglet qu'il faudrait refermer. L'atelier montre
   l'aperçu dans la page, et le document figé par son PDF officiel
   (`ApercuPdfDocument`). La route reste servie à l'API. */
