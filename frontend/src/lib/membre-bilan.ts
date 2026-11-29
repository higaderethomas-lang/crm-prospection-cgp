/** Un membre du bilan d'un foyer, tel que la fiche patrimoniale le sert
 *  (`membres_bilan`, `membres_foyer`). */
export type MembreBilan = {
  personne_id: string;
  prenom: string | null;
  nom: string;
  civilite: string | null;
  revenu_annuel: string;
  /** Le statut professionnel lu sur SA ligne : absent d'un serveur plus
   *  ancien. */
  statut_pro?: string;
};
