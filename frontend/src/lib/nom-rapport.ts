/**
 * Le nom du document de conseil, dit dans une phrase.
 *
 * LE NOM SUIT LE CABINET : « Rapport de conseil » au niveau 1, le
 * titre du niveau 2 et 3 sinon. Pas de « Rapport d'adéquation » (niveau 1
 * avec CIF) : les CGP visés ne sont pas CIF. Le
 * serveur le calcule (`/moi`, `nom_rapport`) ; le front ne le recompose
 * jamais, il l'accorde dans la phrase. Seul le titre de niveau 2 et 3
 * (« Déclaration… ») est féminin. Jumeau back :
 * `cadre_conseil.nom_en_phrase`.
 */
export const NOM_RAPPORT_PAR_DEFAUT = "Rapport de conseil";

