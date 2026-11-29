/**
 * LE SUIVI DES DÉMARCHES ENGAGÉES EN FIN DE R1, côté CGP, hors bilan. Une
 * ligne par démarche. Relance signalée à J+15 si les
 * fonds ne sont pas reçus ; total des fonds reçus disponible pour le R2.
 *
 * raccourci: stocké dans le document de la fiche (clé `demarches`), comme le
 * reste du bilan, sans table dédiée ni migration. Il n'entre dans aucun
 * document imprimé. Plafond : quelques dizaines de lignes par client ; upgrade
 * : une table `demarche` si le suivi doit être interrogé hors fiche.
 */
/* Le rachat vaut pour tout support (livrets,
   assurance-vie, comptes, épargne salariale) ; « provisionnement du compte »
   est retiré. Les deux types d'avant restent lisibles sur une démarche qui les
   porte (`TYPES_DEMARCHE_D_AVANT`), sans plus être proposés. */
export const TYPES_DEMARCHE = [
  { code: "rachat", libelle: "Rachat (tout support)" },
  { code: "transfert", libelle: "Transfert" },
  { code: "vente_immobiliere", libelle: "Vente immobilière" },
  { code: "donation_recue", libelle: "Donation reçue" },
  { code: "heritage", libelle: "Héritage" },
  { code: "cession_entreprise_titres", libelle: "Cession d'entreprise ou de titres" },
  { code: "prime_indemnite", libelle: "Prime ou indemnité (départ, rupture conventionnelle)" },
  { code: "echeance_cat", libelle: "Échéance d'un CAT" },
] as const;



const DELAI_RELANCE_JOURS = 15;

export type Demarche = {
  id: string; type: string; actif: string; etablissement: string;
  montant: string; dateLancement: string; statut: string;
};

export function demarcheVierge(): Demarche {
  return {
    id: `dem-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
    type: "", actif: "", etablissement: "", montant: "", dateLancement: "", statut: "a_lancer",
  };
}

/** Une relance est due 15 jours après le lancement, tant que les fonds ne sont pas reçus. */
export function relanceDue(d: Demarche, aujourdhui: Date = new Date()): boolean {
  if (d.statut === "fonds_recus" || d.statut === "a_lancer") return false;
  const lancee = /^(\d{4})-(\d{2})-(\d{2})/.exec(d.dateLancement);
  if (!lancee) return false;
  const echeance = new Date(Number(lancee[1]), Number(lancee[2]) - 1, Number(lancee[3]) + DELAI_RELANCE_JOURS);
  const jour = new Date(aujourdhui.getFullYear(), aujourdhui.getMonth(), aujourdhui.getDate());
  return jour >= echeance;
}

export function totalFondsRecus(demarches: Demarche[], enNombre: (m: string) => number): number {
  return demarches.filter((d) => d.statut === "fonds_recus").reduce((t, d) => t + enNombre(d.montant), 0);
}
