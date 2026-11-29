/** Le total des charges annuelles du foyer, en trois lignes : « Charges récurrentes »
 *  (le total de la carte du même nom, taxes foncières comprises), « Emprunts »
 *  (mensualités d'emprunt sur douze mois) et « Fiscalité » (impôt sur le
 *  revenu, IFI et contribution sur les hauts revenus cochés). Le bilan
 *  imprimé suit la même structure (`rapports/bilan._tableau_charges`,
 *  `chargesDuFoyer`). La taxe foncière va aux charges récurrentes, pas aux
 *  charges immobilières : la carte et la synthèse disent le même chiffre.
 * Les charges déductibles des biens loués au réel n'y sont pas : non comptées
 * dans le budget. Le loyer est brut ; ces frais sont surtout la taxe foncière et
 * les intérêts, déjà
 *  dans Taxes foncières et Emprunts : les compter ici les compterait deux
 *  fois. Un coût qui n'est compté nulle part ailleurs se saisit en « Autre charge ». */
export function syntheseCharges(
  { recurrentes, emprunts, taxesFoncieres, impotRevenu, ifi, cehr }: {
    /** Hors taxes foncières, qui s'y ajoutent ici. */
    recurrentes: number; emprunts: number; taxesFoncieres: number;
    impotRevenu: number; ifi: number; cehr: number;
  },
) {
  const recurrentesDuFoyer = recurrentes + taxesFoncieres;
  const fiscales = impotRevenu + ifi + cehr;
  return { recurrentes: recurrentesDuFoyer, emprunts, fiscales, total: recurrentesDuFoyer + emprunts + fiscales };
}
