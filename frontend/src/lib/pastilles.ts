/**
 * LES PASTILLES DE DÉTENTEUR, UN SEUL ÉTAT « SÉLECTIONNÉ ». Une couleur par
 * rang ferait trois façons de dire « choisi », et l'anneau de focus bleu du
 * navigateur se lirait comme une quatrième. D'où : le beige plein de la charte (#E7E0D0) pour
 * toute pastille retenue, quel que soit son rang, et un focus clavier en or (2 px).
 *
 * Patrimoine (`EtiquettesDetenteur`, `AttributionBadge`) et Revenus
 * (`BlocRevenus`) les partagent : c'est le même geste sur le même écran.
 */
/* En sombre, `--secondary` et `--muted` se confondent (169 30% 16%) : la
   pastille retenue y prend l'or de la charte en aplat léger. */
export const PASTILLE_RETENUE =
  "bg-secondary text-secondary-foreground border-secondary dark:bg-accent/20 dark:text-accent dark:border-accent/40";
export const PASTILLE_ETEINTE = "bg-muted/30 text-muted-foreground border-transparent hover:bg-muted/50";
export const PASTILLE_FOCUS =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-1 focus-visible:ring-offset-background";
