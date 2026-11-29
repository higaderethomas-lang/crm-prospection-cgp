/**
 * CE QU'UNE FENÊTRE D'AJOUT N'A PAS ENCORE ENREGISTRÉ. Les fenêtres d'actif écrivent leur saisie dans
 * la fiche au fil de l'eau, mais un ajout n'existe qu'après « Enregistrer » :
 * le bien, le support, le titre neufs et les prêts ajoutés dans la fenêtre
 * d'un bien restent hors du corps de l'enregistrement automatique tant que
 * leur fenêtre est ouverte. Fermer sans enregistrer ne laisse ainsi aucune
 * trace au serveur, même si l'onglet se ferme fenêtre ouverte.
 *
 * Sinon le brouillon vide partirait dès l'ouverture (« Ajouter :
 * Disponibilités bancaires » : un placement `type: ""` ; « Ajouter un prêt »
 * puis PTZ : un prêt sans montant, lu « - · - » dans Charges).
 */
import { decalerVersementsPer, type LigneVersementsPer } from "@/lib/versements-per";

/** Les ajouts en cours, un par fenêtre ouverte (une seule l'est à la fois). */
export type Brouillons = {
  /** Le rang d'un bien neuf : lui et ses prêts. */
  bien?: number;
  /** Les prêts ajoutés dans la fenêtre d'un bien existant ; `creditRestant` :
   *  le capital restant dû d'avant du bien, qu'un prêt ajouté a repris (le
   *  champ du bien s'est vidé) : il reste écrit tant que la fenêtre est ouverte,
   *  ce prêt fût-il retiré depuis. */
  prets?: { ids: string[]; rang: number; creditRestant?: string };
  /** Le rang d'un support ou d'une disponibilité neufs (ajout ou copie). */
  placement?: number;
  /** L'identifiant d'un titre attribué neuf. */
  titre?: string;
};

type FicheAvecAjouts = {
  biensImmobiliers: { creditRestant?: string }[];
  credits?: { id: string; bien_id?: string | null }[];
  placementsFinanciers: unknown[];
  titresAttribues: { id: string }[];
  dispositifsDeductions?: LigneVersementsPer[];
};

/** La fiche telle qu'elle part au serveur : sans les ajouts en cours. Même
 *  objet quand il n'y en a aucun. */
export function sansBrouillons<F extends FicheAvecAjouts>(fiche: F, brouillons: Brouillons): F {
  let sortie = fiche;
  const { bien, prets, placement, titre } = brouillons;
  if (bien !== undefined && bien < sortie.biensImmobiliers.length) {
    sortie = {
      ...sortie,
      biensImmobiliers: sortie.biensImmobiliers.filter((_, i) => i !== bien),
      ...(sortie.credits ? { credits: sortie.credits.filter((c) => c.bien_id !== `bien:${bien}`) } : {}),
    };
  }
  if (prets) {
    const bienDuPret = sortie.biensImmobiliers[prets.rang];
    /* Un prêt ajouté reprend le capital restant dû d'avant du bien et vide son
       champ (une seule dette) : tant que l'ajout n'est pas enregistré, la dette
       d'avant reste ce qui est écrit. */
    const rendre = bienDuPret && (bienDuPret.creditRestant ?? "") === "" && (prets.creditRestant ?? "") !== "";
    const avecAjout = sortie.credits?.some((c) => prets.ids.includes(c.id));
    if (avecAjout || rendre) {
      sortie = {
        ...sortie,
        ...(avecAjout ? { credits: sortie.credits!.filter((c) => !prets.ids.includes(c.id)) } : {}),
        ...(rendre ? {
          biensImmobiliers: sortie.biensImmobiliers.map((b, i) => (i === prets.rang ? { ...b, creditRestant: prets.creditRestant } : b)),
        } : {}),
      };
    }
  }
  if (placement !== undefined && placement < sortie.placementsFinanciers.length) {
    sortie = {
      ...sortie,
      placementsFinanciers: sortie.placementsFinanciers.filter((_, i) => i !== placement),
      // Une copie insérée au milieu : les lignes « Versements PER » d'après reprennent leur rang.
      ...(sortie.dispositifsDeductions
        ? { dispositifsDeductions: decalerVersementsPer(sortie.dispositifsDeductions, placement + 1, -1) } : {}),
    };
  }
  if (titre !== undefined && sortie.titresAttribues.some((t) => t.id === titre)) {
    sortie = { ...sortie, titresAttribues: sortie.titresAttribues.filter((t) => t.id !== titre) };
  }
  return sortie;
}

/** Le rebase d'une fiche relue pendant qu'une fenêtre d'ajout est ouverte :
 *  il se fait sur la fiche SANS l'ajout,
 *  comme l'instantané parti au serveur, sinon la liste qui le porte se lirait
 *  modifiée en local et écraserait la relecture. L'ajout se repose ensuite, pris
 *  de la fiche locale.
 *  Limite connue : l'ajout se repose à son rang d'ouverture (un bien neuf en fin de
 *  liste) ; une liste raccourcie ou allongée à distance pendant l'ajout le
 *  décale. Plafond : un ajout par fenêtre, rare en concurrence ; évolution possible : des
 *  identifiants stables sur les biens et les placements. */
export function remettreBrouillons<F extends FicheAvecAjouts>(rebasee: F, locale: F, brouillons: Brouillons): F {
  let sortie = rebasee;
  const { bien, prets, placement, titre } = brouillons;
  const inserer = <T>(liste: T[], rang: number, ligne: T) => [...liste.slice(0, rang), ligne, ...liste.slice(rang)];
  if (bien !== undefined && locale.biensImmobiliers[bien]) {
    sortie = {
      ...sortie,
      biensImmobiliers: inserer(sortie.biensImmobiliers, Math.min(bien, sortie.biensImmobiliers.length), locale.biensImmobiliers[bien]),
      credits: [...(sortie.credits ?? []), ...(locale.credits ?? []).filter((c) => c.bien_id === `bien:${bien}`)],
    };
  }
  if (prets) {
    const ajoutes = (locale.credits ?? []).filter((c) => prets.ids.includes(c.id));
    const bienLocal = locale.biensImmobiliers[prets.rang];
    sortie = {
      ...sortie,
      credits: [...(sortie.credits ?? []).filter((c) => !prets.ids.includes(c.id)), ...ajoutes],
      ...(bienLocal && sortie.biensImmobiliers[prets.rang] ? {
        biensImmobiliers: sortie.biensImmobiliers.map((b, i) => (i === prets.rang ? { ...b, creditRestant: bienLocal.creditRestant } : b)),
      } : {}),
    };
  }
  if (placement !== undefined && locale.placementsFinanciers[placement] !== undefined) {
    const rang = Math.min(placement, sortie.placementsFinanciers.length);
    sortie = {
      ...sortie,
      placementsFinanciers: inserer(sortie.placementsFinanciers, rang, locale.placementsFinanciers[placement]),
      // L'inverse de `sansBrouillons` : les lignes « Versements PER » d'après reprennent un rang.
      ...(sortie.dispositifsDeductions
        ? { dispositifsDeductions: decalerVersementsPer(sortie.dispositifsDeductions, rang, 1) } : {}),
    };
  }
  const titreLocal = titre !== undefined ? locale.titresAttribues.find((t) => t.id === titre) : undefined;
  if (titreLocal) sortie = { ...sortie, titresAttribues: [...sortie.titresAttribues.filter((t) => t.id !== titre), titreLocal] };
  return sortie;
}
