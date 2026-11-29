/**
 * Bouton d'action qui accuse réception : l'icône devient un check un
 * instant, puis redevient elle-même.
 *
 * **Le motif** : un bouton dont l'action se passe ailleurs le signale sur
 * le bouton lui-même, surtout quand rien d'autre ne se passe (pas de
 * modale, pas de page, pas d'onglet, pas de redirection). Copier, envoyer,
 * enregistrer : trois gestes dont le résultat vit
 * ailleurs que sur l'écran (le presse-papier, la boîte du client, la base).
 * Sans signal, le bouton a l'air cassé - d'autant qu'aucun toast ne
 * s'affiche.
 *
 * **Ce n'est pas un compte rendu.** `CompteRendu` écrit une phrase quand un
 * geste échoue ou qu'il faut nommer ce qui est parti ; ici on ne dit rien, on
 * montre. Les deux se cumulent : le check confirme, la phrase explique le
 * refus. Rien à l'écran ne bouge, donc aucun métacommentaire n'apparaît.
 *
 * **Convention d'échec, à respecter chez l'appelant.** Le check ne s'affiche
 * que si le geste a réussi. Un `onGeste` qui attrape lui-même son erreur
 * (le cas de tous ceux qui appellent `refus`) doit alors **renvoyer `false`**,
 * sinon l'écran confirmerait une action refusée. Un `onGeste` qui laisse
 * remonter son exception est couvert sans rien écrire.
 */
import * as React from "react";
import { Check, Loader2, type LucideIcon } from "lucide-react";
import { Button, type ButtonProps } from "@/components/ui/button";

/** Durée du check. Assez pour être vu sans regarder, assez court pour ne pas
 *  survivre au geste suivant sur le même bouton. */
export const DUREE_CONFIRMATION_MS = 1600;

/**
 * L'état « je viens de réussir », pour les surfaces qui ne peuvent pas
 * utiliser `BoutonGeste` : bouton `asChild`, entrée de menu, icône nue.
 */
export function useConfirmationGeste() {
  const [confirme, setConfirme] = React.useState(false);
  const minuteur = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  /* Le minuteur est annulé au démontage ET à chaque nouveau clic : sans cela,
     un composant qui disparaît juste après le geste (une ligne de liste qui
     se réordonne) poserait un état sur un arbre mort. */
  React.useEffect(() => () => {
    if (minuteur.current) clearTimeout(minuteur.current);
  }, []);

  const confirmer = React.useCallback(() => {
    if (minuteur.current) clearTimeout(minuteur.current);
    setConfirme(true);
    minuteur.current = setTimeout(() => setConfirme(false), DUREE_CONFIRMATION_MS);
  }, []);

  return { confirme, confirmer };
}

export interface BoutonGesteProps extends Omit<ButtonProps, "onClick" | "asChild"> {
  /** L'icône du repos, remplacée par le check le temps de la confirmation. */
  icone?: LucideIcon;
  /** Le geste. Renvoyer `false` (ou lever) empêche le check : voir l'entête. */
  onGeste: () => unknown | Promise<unknown>;
  /** Attente pilotée par l'appelant (mutation react-query, `isPending`). */
  enCours?: boolean;
  /** Taille de l'icône quand elle s'écarte du défaut du bouton (`size-4`) :
   *  les barres d'outils du CRM travaillent en `h-3.5 w-3.5`. */
  classeIcone?: string;
}

export const BoutonGeste = React.forwardRef<HTMLButtonElement, BoutonGesteProps>(
  ({ icone: Icone, onGeste, enCours = false, classeIcone, disabled, children, ...props }, ref) => {
    const { confirme, confirmer } = useConfirmationGeste();
    /* Attente interne : un `onGeste` asynchrone qui ne remonte pas son
       `isPending` (une copie, un fetch isolé) fait quand même tourner le
       rouet, sans que l'appelant ait à tenir un état de plus. */
    const [attenteInterne, setAttenteInterne] = React.useState(false);
    const monte = React.useRef(true);
    React.useEffect(() => () => { monte.current = false; }, []);

    const attend = enCours || attenteInterne;

    /* L'ICÔNE QUI ARRIVE SE POSE : rouet puis coche ne se substituent pas
       d'un coup, chacune entre en 250 ms (`icone-entre`, index.css). Pas au
       premier rendu : une page qui s'ouvre ne fait pas éclore tous ses boutons. */
    const etat = attend ? "attente" : confirme ? "confirme" : "repos";
    const etatInitial = React.useRef(etat);
    if (etat !== etatInitial.current) etatInitial.current = "";
    const entre = etatInitial.current === "" ? "icone-entre" : "";

    const cliquer = async () => {
      if (attend) return;
      try {
        const rendu = onGeste();
        if (rendu instanceof Promise) {
          setAttenteInterne(true);
          const resolu = await rendu;
          if (!monte.current) return;
          if (resolu !== false) confirmer();
        } else if (rendu !== false) {
          confirmer();
        }
      } catch {
        /* L'appelant a déjà dit ce qu'il avait à dire (CompteRendu) : ici on
           se contente de ne pas confirmer. */
      } finally {
        if (monte.current) setAttenteInterne(false);
      }
    };

    return (
      <Button ref={ref} disabled={disabled || attend} onClick={cliquer} {...props}>
        {attend ? (
          <span key="attente" className={`inline-flex ${entre}`}>
            <Loader2 className={`animate-spin ${classeIcone ?? ""}`} aria-hidden />
          </span>
        ) : confirme ? (
          <span key="confirme" className={`inline-flex ${entre}`}>
            <Check className={classeIcone} aria-hidden />
          </span>
        ) : Icone ? (
          <span key="repos" className={`inline-flex ${entre}`}>
            <Icone className={classeIcone} aria-hidden />
          </span>
        ) : null}
        {children}
      </Button>
    );
  },
);
BoutonGeste.displayName = "BoutonGeste";

