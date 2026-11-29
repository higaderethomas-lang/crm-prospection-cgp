/**
 * LA DENSITÉ DES LISTES : Portefeuille, Leads et Prospects avaient trois
 * hauteurs de ligne (77, 62 et 54 px), parce
 * que chaque contenu fixait la sienne avec les 16 px verticaux de `TableCell`.
 *
 * Une seule règle désormais : 64 px de ligne au minimum, 10 px de marge
 * verticale de cellule. Les 64 px sont la hauteur que les deux contenus les
 * plus hauts tiennent déjà (les quatre pastilles d'équipement du Portefeuille
 * sur deux rangées, 44 px ; le nom et le poste d'un lead, ou son dernier
 * appel, sur deux lignes) : une ligne d'une seule ligne de texte y garde
 * 22 px d'air de chaque côté, sans gaspiller. Une ligne qui porte plus (un
 * commentaire d'appel, un RDV et son geste) grandit, elle ne se rogne jamais.
 *
 * Sur la LIGNE (`tr`) et non sur la cellule : `[&>td]` passe devant le
 * `py-4` de `TableCell` sans toucher les lignes d'état (chargement, vide,
 * erreur, déplié), qui gardent leur propre marge.
 */
export const LIGNE_DE_LISTE = "h-16 [&>td]:py-2.5";

/** La gouttière horizontale du Portefeuille et des Prospects : 12 px, 16 px
 *  dès 1 100 px de cadre (« de l'air »).
 *  Sélecteur ENFANT de spécificité (0,1,1) : il cède la première et la
 *  dernière cellule à la marge de bord de `Table` (24 px), et ne traverse
 *  pas un tableau imbriqué dans une ligne dépliée. */
export const GOUTTIERE_DE_LISTE = "[&>*>tr>*]:px-3 [@container(min-width:1100px)]:[&>*>tr>*]:px-4";

/** La gouttière des Leads, 8 px : dix colonnes
 *  dans un cadre de 974 px à 1 280 px barre dépliée. */
export const GOUTTIERE_DE_LISTE_DENSE = "[&>*>tr>*]:px-2";

/**
 * LA PLACE VA À CE QUI EST RENSEIGNÉ :
 * à 1 280 px, une page de leads société n'avait que la colonne Société de
 * remplie, et elle se coupait à 80 px (« BOLTON ... ») à côté de colonnes
 * Dirigeant, Dernière action, Pris le, Prochaine action à « - ».
 *
 * Dirigeant et Société ne sont plus bornées à une largeur fixe. Leur texte
 * vit dans une grille `minmax(0, 1fr)` : il ne réclame RIEN au minimum (il se
 * tronque, valeur entière en infobulle) et toute sa longueur au maximum. La
 * table répartit donc la place libre selon ce que chaque colonne porte
 * vraiment : une colonne à « - » sur toute la page garde la largeur de son
 * intitulé, une colonne remplie prend le reste. Plancher : 80 px de cellule,
 * atteint seulement quand toutes les colonnes sont pleines, posé seulement sur
 * une cellule renseignée ; à 96 px, « Tous les leads » en mode sélection
 * (colonne de cases en plus) débordait encore de 16 px à 1 280 (mesuré).
 *
 * Pas de largeur en pourcentage : une colonne en `%` affamait toutes les
 * autres à leur largeur minimale, même à 1 400 px de cadre (mesuré).
 */
export const CELLULE_EXTENSIBLE = "min-w-[80px]";
export const TEXTE_EXTENSIBLE = "grid grid-cols-[minmax(0,1fr)]";

/** Une ligne secondaire de cellule (commentaire d'appel) prend la largeur que
 *  les autres lignes donnent à la colonne, jamais plus : `w-0` l'empêche de
 *  fixer la colonne, `min-w-full` lui rend toute la largeur de la cellule. */
export const LIGNE_SECONDAIRE = "block w-0 min-w-full truncate";
