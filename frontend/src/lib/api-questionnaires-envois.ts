/**
 * Les envois de questionnaire et leurs résultats FIGÉS.
 *
 * L'accès aux questions et le résultat sont nettement séparés : le résultat est
 * figé et non modifiable ; pour modifier une réponse, on renvoie un lien au
 * client, pas d'édition directe.
 *
 * IL N'Y A PAS DE FONCTION DE MODIFICATION ici, et il ne doit pas y en avoir :
 * l'API n'expose ni `PUT` ni `PATCH` sous `/questionnaires`. Le seul geste
 * d'écriture est `figerLeQuestionnaireRempli`, qui fige une fois ce que
 * l'écran porte - le conseiller remplit avec le client et envoie pour lui.
 */

import { ouvrirDocument, telechargerDocument } from "@/lib/telechargement";

/** Télécharge le PDF d'un résultat figé.
 *
 *  UN FETCH AUTHENTIFIÉ, pas un `<a href>` : la route est celle du CGP
 *  (`UtilisateurDep`), le jeton vit en mémoire du navigateur et ne voyage
 *  jamais dans une URL. Un lien nu partirait sans en-tête `Authorization` et
 *  rendrait 401.
 *
 *  **Rien ne s'ouvre** : le questionnaire figé est une
 *  pièce qu'on emporte, pas une page qu'on consulte. Le patron `window.open`
 *  sortirait le conseiller de l'historique du client (`lib/telechargement.ts`).
 */
/**
 * Le même PDF, OUVERT dans un nouvel onglet.
 *
 * Comme le DER ou le bilan patrimonial, un questionnaire ou un contrôle LCB-FT
 * figé s'ouvre dans un nouvel onglet ou se télécharge. Les deux gestes d'un
 * document figé, écrits comme pour les documents réglementaires
 * (`ouvrirPdfDocument`) : même helper, même onglet d'attente nommé.
 */
export async function ouvrirPdfQuestionnaire(
  envoiId: string,
  titre?: string,
): Promise<void> {
  await ouvrirDocument(
    `/questionnaires/${envoiId}/pdf`,
    { code: "pdf_indisponible", message: "Le PDF n'a pas pu être ouvert." },
    titre,
  );
}

export async function telechargerPdfQuestionnaire(envoiId: string): Promise<void> {
  await telechargerDocument(`/questionnaires/${envoiId}/pdf`, {
    repli: "questionnaire.pdf",
    erreur: {
      code: "pdf_indisponible",
      message: "Erreur de telechargement du PDF.",
    },
  });
}
