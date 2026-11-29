/**
 * LES EXERCICES D'UNE SOCIÉTÉ : une seule définition, deux écrans.
 *
 * Le modèle de fiche société imprimée les répartit sur deux tableaux
 * (« Qualification » pour le résultat courant, les disponibilités, le BFR et le
 * matelas ; « Chiffres » pour le CA, l'IS, le résultat net et les dividendes).
 *
 * DEUX SURFACES DE SAISIE, UNE SEULE DONNÉE :
 * - l'audit du dirigeant (onglet Patrimoine professionnel) montre QUATRE
 *   lignes sur le dernier exercice clos, et rien de plus : c'est un écran de
 *   rendez-vous, il tient en un coup d'oeil ;
 * - la fiche société montre le tableau ENTIER, huit lignes sur quatre
 *   exercices (neuf sur le PDF imprimé, la ligne « Année » en moins, voir
 *   `LIGNES_EXERCICE`). Les quatre premières lignes suffisent au rendez-vous,
 *   le détail se saisit sur la fiche.
 * Les deux écrivent les mêmes clés du même JSONB (`societes[].exercices[]`
 * de la fiche du dirigeant) : une case saisie d'un côté se lit de l'autre.
 *
 * POURQUOI CE MODULE EXISTE. Les deux écrans en portaient chacun leur
 * définition : neuf champs côté audit, cinq côté fiche société. Résultat :
 * le conseiller saisissait le résultat courant avant impôt, l'impôt sur les
 * sociétés, le BFR et le matelas de sécurité, et la fiche société n'en montrait
 * AUCUN - quatre chiffres saisis pour rien, et une fiche qui semblait complète en
 * cachant la moitié du bloc 02.
 *
 * Une seule liste, donc, et l'ordre du PDF. Ajouter une ligne ici la fait
 * apparaître des deux côtés le même jour.
 */

/** Un exercice : la colonne d'un tableau à quatre (N-3, N-2, N-1, en cours
 *  prévisionnel). `annee` n'est PLUS une ligne de saisie : le rang (N-3, N-2,
 *  N-1) suffit à l'écran. La clé reste dans le type et dans une fiche déjà
 *  remplie (rien n'est purgé), simplement plus affichée ni saisie : voir
 *  `LIGNES_EXERCICE` plus bas. */
export type ExerciceSociete = {
  annee: string;
  chiffreAffaires: string;
  resultatCourantAvantImpot: string;
  impotSocietes: string;
  resultatNet: string;
  dividendesDistribues: string;
  disponibilites: string;
  bfr: string;
  matelasSecurite: string;
};

/** Les HUIT lignes de saisie du tableau, dans l'ordre et avec les libellés
 *  des deux PDF (D1 p.2 « CHIFFRES », D2 p.2 « CHIFFRES », à l'identique).
 *
 *  Le PDF porte une neuvième ligne, « Année (à renseigner) », RETIRÉE de l'écran :
 *  l'en-tête de colonne (le RANG, « N-3 »...) suffit à situer l'exercice, la
 *  ligne était redondante à l'usage. Assumé : sans millésime saisi, rouvrir une
 *  fiche plus tard ne dit plus quelle année civile porte chaque colonne - ce que
 *  la ligne existait justement pour fixer. `annee` reste dans `ExerciceSociete`
 *  (fiche déjà remplie, JSONB), simplement hors de cette liste. */
export const LIGNES_EXERCICE: { cle: keyof ExerciceSociete; libelle: string }[] = [
  { cle: "chiffreAffaires", libelle: "Chiffre d'affaires" },
  { cle: "resultatCourantAvantImpot", libelle: "Résultat courant avant impôt" },
  { cle: "impotSocietes", libelle: "Impôt sur les sociétés" },
  { cle: "resultatNet", libelle: "Résultat net" },
  { cle: "dividendesDistribues", libelle: "Dividendes distribués" },
  { cle: "disponibilites", libelle: "Disponibilités (ligne du bilan)" },
  { cle: "bfr", libelle: "Besoin d'exploitation / BFR" },
  { cle: "matelasSecurite", libelle: "Matelas de sécurité souhaité" },
];

/** CE QUE L'AUDIT DEMANDE, et rien de plus : chiffre d'affaires, résultat
 *  courant avant impôts, impôt sur les sociétés, disponibilités. Le détail
 *  se saisit sur la fiche.
 *
 *  L'audit du dirigeant est un écran de RENDEZ-VOUS : il tient en un coup
 *  d'oeil. Huit lignes sur quatre exercices, c'est trente-deux cases à
 *  remplir en parlant. Les quatre qui restent sont celles qui font détecter
 *  l'opportunité ; les autres ne changent pas de nom dans le JSONB et se
 *  saisissent sur la fiche société, dans le tableau entier. */
export const LIGNES_EXERCICE_AUDIT = LIGNES_EXERCICE.filter(
  (ligne) => ["chiffreAffaires", "resultatCourantAvantImpot",
    "impotSocietes", "disponibilites"].includes(ligne.cle),
);

/* LES QUATRE COLONNES, dans l'ordre du PDF (« EXERCICE | N-3 | N-2 | N-1 |
   EN COURS (PRÉV.) », à l'identique). Le rang est le SEUL repère
   d'exercice à l'écran : la ligne « Année », qui
   portait le millésime civil, est retirée (voir `LIGNES_EXERCICE`).

   ELLES VIVENT ICI ET PAS DANS `pages/FicheClient` : la fiche société les
   demande aussi (le détail des exercices s'y saisit), et un écran n'importe pas un
   autre écran de trois mille lignes pour
   quatre constantes. */
export const RANGS_EXERCICE = ["N-3", "N-2", "N-1", "En cours (prév.)"] as const;

/** Le dernier exercice CLOS : celui dont le chiffre d'affaires se lit à plat
 *  dans le formulaire de la société, et le seul que l'audit du dirigeant saisit.
 *  */
export const RANG_DERNIER_EXERCICE_CLOS = RANGS_EXERCICE.indexOf("N-1");

/** Un exercice vierge : toutes les cases du tableau de chiffres à blanc. */
export function exerciceVierge(): ExerciceSociete {
  return {
    annee: "", chiffreAffaires: "", resultatCourantAvantImpot: "",
    impotSocietes: "", resultatNet: "", dividendesDistribues: "",
    disponibilites: "", bfr: "", matelasSecurite: "",
  };
}

/** Les exercices d'une société, TOUJOURS quatre et TOUJOURS complets.
 *
 *  Une société ancienne peut ne pas avoir la clé, et un audit se remplit au
 *  rythme des rendez-vous : un exercice à trois cases est l'état normal. On
 *  COMPLÈTE plutôt que de réécrire la fiche au chargement (le bilan pose, il
 *  n'écrase jamais) - et les cases manquantes doivent exister pour que la saisie
 *  les rende contrôlées.
 *
 *  Prend n'importe quoi qui porte des exercices : la ligne d'audit du
 *  dirigeant (`SocietePro`, cases pleines) comme ce que la fiche société en
 *  lit (`SocieteAudit`, cases partielles). */
export function exercicesDe(
  societe: { exercices?: Partial<ExerciceSociete>[] } | undefined,
): ExerciceSociete[] {
  const poses = societe?.exercices ?? [];
  return RANGS_EXERCICE.map((_, rang) => ({
    ...exerciceVierge(), ...(poses[rang] ?? {}),
  }));
}

/** UNE CASE QUE LE SERVEUR PORTAIT AUTREMENT, et que la reprise a gardée
 *  telle que le conseiller l'avait tapée. */
export type EcartExercice = {
  libelle: string;
  rang: string;
  valeurServeur: string;
};

/** LA REPRISE APRÈS UNE RELECTURE : la saisie gagne, le reste suit.
 *
 *  Le cas : la fiche du dirigeant est relue sous les doigts du conseiller (un
 *  refus de version qu'on recharge, un renommage de la raison sociale, la
 *  désignation d'un signataire - tous invalident la clé). Reprendre la version du
 *  serveur telle quelle effaçait la saisie en cours, sans un envoi ni un signal :
 *  deux secondes de débounce suffisaient à perdre un matelas de sécurité.
 *
 *  La règle est celle de la fiche client (`rebaserFiche`) : une case QU'ON A
 *  TOUCHÉE depuis la dernière lecture garde ce qu'on a tapé ; une case qu'on n'a
 *  pas touchée prend ce que le serveur porte maintenant. Le troisième chemin
 *  (faire choisir) demanderait un écran par case.
 *
 *  `ecrases` dit ce que le serveur portait sur les cases où les deux ont
 *  changé : c'est le seul vrai conflit, et le conseiller doit le voir plutôt
 *  que de le découvrir au prochain rendez-vous.
 *
 *  @param base    les exercices tels qu'ils étaient à la dernière lecture.
 *  @param locale  ce qu'il y a à l'écran maintenant.
 *  @param serveur ce que la relecture rapporte.
 */
export function rebaserExercices(
  base: ExerciceSociete[],
  locale: ExerciceSociete[],
  serveur: ExerciceSociete[],
): { exercices: ExerciceSociete[]; ecrases: EcartExercice[] } {
  const ecrases: EcartExercice[] = [];
  const exercices = RANGS_EXERCICE.map((rang, i) => {
    const avant = base[i] ?? exerciceVierge();
    const ici = locale[i] ?? exerciceVierge();
    const la = serveur[i] ?? exerciceVierge();
    const fusion = { ...la };
    for (const { cle, libelle } of LIGNES_EXERCICE) {
      if (ici[cle] === avant[cle]) continue;
      fusion[cle] = ici[cle];
      if (la[cle] !== avant[cle]) {
        ecrases.push({ libelle, rang, valeurServeur: la[cle] });
      }
    }
    return fusion;
  });
  return { exercices, ecrases };
}
