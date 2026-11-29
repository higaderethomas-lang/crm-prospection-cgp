import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";

import { cn } from "@/lib/utils";
import { useRetourAuDeclencheur } from "@/hooks/useRetourAuDeclencheur";

const Dialog = DialogPrimitive.Root;

const DialogTrigger = DialogPrimitive.Trigger;

const DialogPortal = DialogPrimitive.Portal;


/* PAS DE GLISSEMENT À L'OUVERTURE : la modale semblerait s'ouvrir mal au
   début. Le patron shadcn combine un centrage par
   `translate(-50%,-50%)` avec `slide-in-from-left-1/2` et
   `slide-in-from-top-[48%]` : la fenêtre part donc du coin haut-gauche et
   glisse en diagonale jusqu'au centre. Sur une petite fenêtre le trajet
   passe inaperçu ; sur une grande - 1280 px de haut - il est long, et la fenêtre paraît mal placée le temps de
   l'animation. Reste le fondu et le zoom, qui n'ont pas ce défaut : la
   fenêtre naît à sa place. Corrigé ICI, pour toutes les fenêtres de
   l'application : le défaut ne tient pas à celle-là. */
const DialogOverlay = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Overlay>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Overlay>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Overlay
    ref={ref}
    className={cn(
      "fixed inset-0 z-50 bg-[hsl(222_30%_12%/0.4)] backdrop-blur-sm data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0",
      className,
    )}
    {...props}
  />
));
DialogOverlay.displayName = DialogPrimitive.Overlay.displayName;

/**
 * Convention du repo : **un dialogue sans `DialogDescription` passe
 * `aria-describedby={undefined}`**.
 *
 * Radix câble `aria-describedby` sur le contenu quoi qu'il arrive, vers
 * l'identifiant qu'il réserve à la description. Sans `DialogDescription`,
 * l'attribut pointe donc sur un élément qui n'existe pas : un lecteur d'écran
 * cherche une description introuvable, et la console avertit à chaque
 * ouverture. `aria-describedby={undefined}` n'est pas un bâillon, c'est la
 * réponse juste : ce dialogue n'a pas de description.
 *
 * Le défaut ne peut pas vivre ici : le poser dans ce composant couperait le
 * lien des quatorze dialogues qui, eux, portent une vraie description.
 */
const DialogContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content> & {
    /** Masque la croix de fermeture : pour les fenêtres dont le CONTENU
     *  porte déjà son propre geste de fermeture. Deux
     *  fermetures dans le même coin ne se choisissent pas. */
    sansCroix?: boolean;
    /** Ouverture et fermeture sans animation (voile compris) : pour les
     *  fenêtres ouvertes au clavier, comme la palette Cmd+K. */
    instantane?: boolean;
  }
>(({ className, children, sansCroix = false, instantane = false, onOpenAutoFocus, onCloseAutoFocus, ...props }, ref) => {
  /* Le focus revient au déclencheur : voir `useRetourAuDeclencheur`. */
  const retourFocus = useRetourAuDeclencheur(onOpenAutoFocus, onCloseAutoFocus);
  return (
  <DialogPortal>
    <DialogOverlay className={instantane ? "data-[state=open]:!animate-none data-[state=closed]:!animate-none" : undefined} />
    <DialogPrimitive.Content
      ref={ref}
      className={cn(
        "fixed left-[50%] top-[50%] z-50 grid w-full max-w-lg translate-x-[-50%] translate-y-[-50%] gap-4 border border-[color:var(--verre-bord)] bg-card/[0.97] backdrop-blur-xl p-6 shadow-flottant solide:bg-card solide:backdrop-blur-none duration-200 [animation-timing-function:cubic-bezier(0.23,1,0.32,1)] data-[state=closed]:duration-150 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 sm:rounded-card",
        instantane && "data-[state=open]:!animate-none data-[state=closed]:!animate-none",
        className,
      )}
      {...retourFocus}
      {...props}
    >
      {children}
      {/* LA CROIX EST UN BOUTON. Une icône nue à 70 % d'opacité, posée dans
          le coin sans cible ni fond, semblerait mal placée et flotterait
          au-dessus du contenu d'une fenêtre haute et défilante. Elle a la forme des autres
          boutons discrets de l'app - rond de 32 px, cible tactile pleine,
          fond au survol - et son fond la détache du texte qui passe
          dessous. `z-10` : dans une fenêtre défilante, le contenu ne lui
          passe pas par-dessus. Anneau au seul clavier (`focus-visible`,
          sinon l'anneau resterait allumé après un clic) et retour à l'appui
          sous le doigt. */}
      {!sansCroix && (
      <DialogPrimitive.Close
        className="absolute right-3 top-3 z-10 inline-flex h-8 w-8 items-center justify-center rounded-full bg-card/80 text-muted-foreground backdrop-blur-sm ring-offset-background transition-[color,background-color,transform] duration-150 ease-out hover:bg-muted hover:text-foreground active:scale-[0.94] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:pointer-events-none"
      >
        <X className="h-4 w-4" />
        {/* « Fermer LA FENÊTRE » et non « Fermer » : plusieurs écrans
            portent leur propre bouton « Fermer » dans le contenu, et deux
            noms accessibles identiques ne se choisissent pas. */}
        <span className="sr-only">Fermer la fenêtre</span>
      </DialogPrimitive.Close>
      )}
    </DialogPrimitive.Content>
  </DialogPortal>
  );
});
DialogContent.displayName = DialogPrimitive.Content.displayName;

const DialogHeader = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div className={cn("flex flex-col space-y-1.5 text-center sm:text-left", className)} {...props} />
);
DialogHeader.displayName = "DialogHeader";

const DialogFooter = ({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) => (
  <div className={cn("flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2", className)} {...props} />
);
DialogFooter.displayName = "DialogFooter";

const DialogTitle = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Title>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Title>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Title
    ref={ref}
    // Même titre que l'alerte et le tiroir : `leading-none`
    // collerait les lignes d'un titre long, tracking réglé pour 18 px.
    className={cn("text-lg font-semibold leading-snug tracking-[-0.014em]", className)}
    {...props}
  />
));
DialogTitle.displayName = DialogPrimitive.Title.displayName;

const DialogDescription = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Description>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Description>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Description ref={ref} className={cn("text-sm text-muted-foreground", className)} {...props} />
));
DialogDescription.displayName = DialogPrimitive.Description.displayName;

export {
  Dialog,
  
  
  
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
};
