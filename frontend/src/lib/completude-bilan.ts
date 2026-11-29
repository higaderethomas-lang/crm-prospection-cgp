/**
 * LA COMPLÉTUDE DU BILAN : pourcentage par
 * étiquette et global, et la liste des champs indispensables encore vides.
 * Seuls les champs indispensables comptent. Un bloc d'actifs vide vaut « rien
 * à déclarer » et ne compte pas. À 100 %, bilan et conformité peuvent
 * partir ; un client sans actif ni passif atteint donc 100 %.
 *
 * Le compte courant n'est pas exigé ; une personne sans revenu saisi n'a pas
 * de revenu et les charges ne sont pas obligatoires : « Revenus » et
 * « Charges » n'exigent rien. Pas de case « Aucun revenu ».
 *
 * LISTE À VALIDER avec la conformité du cabinet : elle se change ici, en un
 * seul endroit.
 */

export type SectionCompletude = "etat-civil" | "patrimoine" | "revenus" | "charges" | "fiscalite" | "objectifs";

/** L'ordre du menu, Fiscalité avant Charges ;
 *  les rubriques de la complétude se lisent dans l'ordre de ces clés. */
export const TITRES_SECTIONS: Record<SectionCompletude, string> = {
  "etat-civil": "État civil", patrimoine: "Patrimoine", revenus: "Revenus",
  fiscalite: "Fiscalité", charges: "Charges", objectifs: "Objectifs",
};

/** Les blocs qui pouvaient être déclarés sans objet (« Aucun », puis « Rien
 *  d'autre à déclarer »). Aucun ne compte plus dans
 *  la complétude ; les réponses stockées restent en base, sans effet. */
export const BLOCS_SANS_OBJET = {
  immobilier: { section: "patrimoine", libelle: "Immobilier" },
  placementsInvestis: { section: "patrimoine", libelle: "Supports financiers" },
  /* Ces trois cases ne comptent plus dans la complétude.
     « revenu » n'a plus d'écran : une réponse déjà stockée dans
     `blocsSansObjet` reste en base, sans effet. */
  revenu: { section: "revenus", libelle: "Revenus" },
  credit: { section: "charges", libelle: "Crédits" },
  chargeRecurrente: { section: "charges", libelle: "Charges récurrentes" },
} as const;

/** L'identité de CHAQUE membre du
 *  couple compte. Ces champs sont exigés aussi de la seconde personne, sous une clé
 *  suffixée (`civilite2`) que la fiche pose sur son bloc d'état civil. */
export const CHAMPS_SECONDE_PERSONNE = ["civilite", "nom", "prenom", "dateNaissance"] as const;
export const cleSecondePersonne = (champ: string): string => `${champ}2`;
export const estCleSecondePersonne = (cle: string): boolean =>
  CHAMPS_SECONDE_PERSONNE.some((champ) => cleSecondePersonne(champ) === cle);

/** Les situations qui appellent un régime matrimonial (marié ou pacsé). */
const SITUATIONS_REGIME_EXIGE: ReadonlySet<string> = new Set(["Marié(e)", "Remarié(e)", "Pacsé(e)"]);

export type FaitsBilan = {
  personne: {
    civilite?: string; nom?: string; prenom?: string; dateNaissance?: string; lieuNaissance?: string;
    telephone?: string; email?: string; statutPro?: string; profession?: string;
  };
  /** La seconde personne du couple, quand elle se saisit SUR CETTE FICHE ; absente
   *  sinon (personne seule, ou conjoint qui a sa propre fiche). */
  personne2?: { civilite?: string; nom?: string; prenom?: string; dateNaissance?: string };
  adresse: { adresse?: string; codePostal?: string; ville?: string };
  situationMatrimoniale: string;
  /** Exigé quand la situation l'appelle (`SITUATIONS_REGIME_EXIGE`). */
  regimeMatrimonial?: string;
  nbBiens: number; nbPlacementsInvestis: number; nbEpargneRetraite: number; nbSocietes: number;
  tmi: string; impotRevenu: string;
  capaciteEpargne: boolean; nbObjectifs: number;
  blocsSansObjet: readonly string[];
};

/** `cle` désigne le champ à l'écran (`components/commun/ChampsManquants`) :
 *  `data-champ-bilan` sur la fiche. `bloc.<nom>` pour un bloc validable par « Aucun ». */
export type ChampManquant = { section: SectionCompletude; cle: string; libelle: string };
export type Completude = {
  global: number;
  parSection: Record<SectionCompletude, number>;
  manquants: ChampManquant[];
};

const vide = (v: string | undefined) => (v ?? "").trim() === "";

export function completudeBilan(f: FaitsBilan): Completude {
  const exigences: (ChampManquant & { ok: boolean })[] = [];
  const exige = (section: SectionCompletude, cle: string, libelle: string, ok: boolean) =>
    exigences.push({ section, cle, libelle, ok });

  const p = f.personne;
  exige("etat-civil", "civilite", "Civilité", !vide(p.civilite));
  exige("etat-civil", "nom", "Nom", !vide(p.nom));
  exige("etat-civil", "prenom", "Prénom", !vide(p.prenom));
  exige("etat-civil", "dateNaissance", "Date de naissance", !vide(p.dateNaissance));
  exige("etat-civil", "lieuNaissance", "Lieu de naissance", !vide(p.lieuNaissance));
  exige("etat-civil", "telephone", "Téléphone", !vide(p.telephone));
  exige("etat-civil", "email", "Email", !vide(p.email));
  exige("etat-civil", "adresse", "Adresse", !vide(f.adresse.adresse) && !vide(f.adresse.codePostal) && !vide(f.adresse.ville));
  exige("etat-civil", "situationMatrimoniale", "Situation matrimoniale", !vide(f.situationMatrimoniale));
  if (SITUATIONS_REGIME_EXIGE.has(f.situationMatrimoniale)) {
    exige("etat-civil", "regimeMatrimonial", "Régime matrimonial", !vide(f.regimeMatrimonial));
  }
  exige("etat-civil", "statutPro", "Statut professionnel", !vide(p.statutPro));
  exige("etat-civil", "profession", "Profession", !vide(p.profession));
  if (f.personne2) {
    const p2 = f.personne2;
    exige("etat-civil", cleSecondePersonne("civilite"), "Civilité de la seconde personne", !vide(p2.civilite));
    exige("etat-civil", cleSecondePersonne("nom"), "Nom de la seconde personne", !vide(p2.nom));
    exige("etat-civil", cleSecondePersonne("prenom"), "Prénom de la seconde personne", !vide(p2.prenom));
    exige("etat-civil", cleSecondePersonne("dateNaissance"), "Date de naissance de la seconde personne", !vide(p2.dateNaissance));
  }

  /* Un bloc d'actifs vide vaut
     « rien à déclarer », sans clic ; l'immobilier et les supports financiers ne
     sont plus exigés. Jumeau serveur : `donnees_bilan._ATTENDUS`.
     Les placements alternatifs sont vides par défaut
     et comptent comme complets ; ils ne se remplissent que si le CGP en ajoute un.
     Épargne retraite et Titres de sociétés de même :
     pas de case « Aucun », un bloc vide n'empêche pas les 100 %. */

  /* « Revenus » et « Charges »
     n'exigent rien ; une étiquette sans exigence vaut 100 %.
     « Revenus du foyer » (Fiscalité) n'est pas exigé, c'est un total calculé
     que rien ne permet de saisir. Pas de réponse « Aucun revenu » : un foyer
     sans revenu saisi n'a pas de revenu, et sa complétude reste bonne. */

  exige("fiscalite", "tmi", "TMI", !vide(f.tmi));
  exige("fiscalite", "impotRevenu", "Impôt sur le revenu", !vide(f.impotRevenu));

  exige("objectifs", "effortEpargneMensuel", "Capacité d'épargne mensuelle", f.capaciteEpargne);
  exige("objectifs", "objectifs", "Au moins un objectif", f.nbObjectifs > 0);

  const pourcentage = (liste: typeof exigences) =>
    liste.length === 0 ? 100 : Math.round((liste.filter((e) => e.ok).length / liste.length) * 100);
  const sections = Object.keys(TITRES_SECTIONS) as SectionCompletude[];
  return {
    global: pourcentage(exigences),
    parSection: Object.fromEntries(
      sections.map((s) => [s, pourcentage(exigences.filter((e) => e.section === s))]),
    ) as Record<SectionCompletude, number>,
    manquants: exigences.filter((e) => !e.ok).map(({ section, cle, libelle }) => ({ section, cle, libelle })),
  };
}
