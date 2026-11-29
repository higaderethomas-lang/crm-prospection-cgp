/**
 * Le nom de chaque questionnaire, écrit une fois pour toute l'application.
 *
 * **Le motif** : un seul nom pour une même chose. Sinon le même
 * questionnaire s'appellerait « Connaissance & expérience » sur sa carte,
 * « Questionnaire de connaissance client (QCT) » dans le wizard de
 * signature et « Questionnaire connaissance et expérience » sur le portail
 * du client : trois noms pour un document, dont deux que le conseiller
 * doit traduire.
 *
 * Ces libellés ne se recopient pas d'un fichier à l'autre : la divergence
 * n'attendrait que le premier ajustement. Ils vivent ici, et
 * les surfaces les importent.
 */

/** Les deux questionnaires que le client remplit seul. */
export type ModeleQuestionnaireClient = "connaissance" | "esg";

const LIBELLES_QUESTIONNAIRE: Record<ModeleQuestionnaireClient, string> = {
  connaissance: "Connaissance & expérience",
  esg: "Préférences de durabilité",
};

/**
 * Le même nom, préfixé, pour les listes où le questionnaire voisine avec
 * des documents d'une autre nature (l'étape « Documents » du wizard de
 * signature) : sans le préfixe, « Préférences de durabilité » se lit comme
 * une rubrique du dossier plutôt que comme une pièce à signer.
 */
export function libelleQuestionnaireSigne(modele: ModeleQuestionnaireClient): string {
  return `Questionnaire : ${LIBELLES_QUESTIONNAIRE[modele].toLocaleLowerCase("fr")}`;
}
