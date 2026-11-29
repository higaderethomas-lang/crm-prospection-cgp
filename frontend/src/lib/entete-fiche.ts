/**
 * LA RANGÉE NOM / ACTIONS DE L'EN-TÊTE DE FICHE, commune à la fiche personne et à la fiche société.
 *
 * Le titre a la priorité. Sa base est sa largeur naturelle (`basis-auto`),
 * plus une base nulle (`flex-1 lg:basis-0`) : à 1280 px, le bloc d'actions
 * (581 px) garderait sa largeur et broierait « Mireille SAUVAGE et Joris
 * GUILLOT » en 115 px sur cinq lignes, coupé en milieu de mot. Quand le
 * nom ne tient pas à côté des actions, ce sont les actions qui passent à la
 * ligne, calées à droite (`ml-auto`) ; le titre garde la rangée entière et
 * ne se replie qu'aux espaces.
 *
 * `basis-full` sous `lg` : sur un écran étroit, le nom a toujours sa ligne.
 * `min-w-0` : sous un nom insécable, le bloc cède à la
 * largeur de la rangée au lieu de sortir de l'écran ; le `break-words` du
 * titre ne coupe alors qu'un mot plus large que la rangée entière.
 */
export const TITRE_ENTETE_FICHE =
  "flex min-w-0 flex-auto basis-full flex-wrap items-center gap-x-3 gap-y-1 lg:basis-auto";

export const ACTIONS_ENTETE_FICHE =
  "ml-auto flex flex-wrap items-center justify-end gap-2 pt-1 sm:shrink-0";

/**
 * LE BANDEAU DE LA FICHE, PLEINE LARGEUR, CLOS PAR UN FILET : retour, nom, gestes et rattachements au-dessus ; le
 * menu et le contenu dessous. UN SEUL filet, sous le bandeau, et pas entre le
 * nom et les rattachements : deux filets à 40 px l'un de l'autre,
 * sans rien entre eux sur une société sans dirigeant, se liraient en double.
 */
export const BANDEAU_FICHE = "mb-5 border-b border-border/60 pb-5";
