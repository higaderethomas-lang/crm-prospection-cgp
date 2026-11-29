/**
 * La situation familiale, partagée par la fiche (bloc « Situation
 * familiale ») et la fenêtre de création d'un prospect (elle se renseigne dès la
 * création). Sortie de
 * `pages/FicheClient` pour que la fenêtre n'importe pas toute la fiche.
 */

/** LES SIX SITUATIONS PROPOSÉES À LA SAISIE : célibataire, marié, pacsé,
 *  union libre, divorcé, veuf. Les autres valeurs restent connues et sont conservées sur les
 *  fiches qui les portent (ajoutées au menu, voir `situationsProposees` de
 *  la fiche). */
export const SITUATIONS_A_LA_SAISIE: readonly string[] = [
  "Célibataire", "Marié(e)", "Pacsé(e)", "Union libre", "Divorcé(e)", "Veuf(ve)",
];

/** LA CELLULE VIVANTE : hors célibataire, une cellule s'ouvre (marié,
 *  pacsé, union libre, divorcé, veuf), à remplir sans que rien ne bloque l'enregistrement. Un conjoint
 *  ACTUEL se saisit dans l'onglet de la seconde personne ; un conjoint
 *  PRÉCÉDENT (divorcé, veuf) s'écrit à part, il n'est pas du foyer. */
export function celluleConjoint(situation: string): {
  precedent: boolean; titre: string; date: string;
} | null {
  switch (situation) {
    case "": case "Célibataire": case "Aucune relation":
      return null;
    case "Marié(e)": case "Remarié(e)":
      return { precedent: false, titre: "Conjoint", date: "Date du mariage" };
    case "Pacsé(e)":
      return { precedent: false, titre: "Partenaire de PACS", date: "Date du PACS" };
    case "Union libre":
      return { precedent: false, titre: "Concubin(e)", date: "Date de début de l'union" };
    case "Divorcé(e)":
      return { precedent: true, titre: "Conjoint précédent", date: "Date de l'union" };
    case "Veuf(ve)":
      return { precedent: true, titre: "Conjoint précédent (décédé)", date: "Date de l'union" };
    default:
      return { precedent: false, titre: "Conjoint", date: "Date de l'union" };
  }
}
