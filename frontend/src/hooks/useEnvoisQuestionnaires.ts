/**
 * L'historique des envois de questionnaire d'une personne.
 *
 * UNE SEULE requête pour toutes les cartes de la fiche : elles se verrouillent
 * toutes sur le même historique, et une requête par carte aurait fait quatre
 * appels pour une page.
 */

export const clesEnvoisQuestionnaires = (personneId: string) =>
  ["personne", personneId, "questionnaires-envois"] as const;

