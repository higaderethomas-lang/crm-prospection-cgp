/**
 * Un geste qui détruit un réglage côté serveur se confirme : réinitialiser un
 * modèle de mail ou une signature, supprimer une signature détaillée ou une
 * clé, déconnecter une boîte Gmail. Sans confirmation, un clic de trop
 * effacerait un texte que le conseiller a écrit, sans retour arrière.
 *
 * Même fenêtre que celle du compte Yousign (`CarteCompteYousign`) : le titre
 * nomme l'objet, la phrase dit ce qui est perdu, le bouton porte le verbe nu
 * du geste. Le déclencheur est le bouton existant, passé en enfant, tel
 * quel : l'écran ne change pas, le clic ouvre la fenêtre au lieu d'agir.
 */
import type { ReactNode } from "react";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";

export function ConfirmationGeste({
  titre, description, action, onConfirmer, children, destructif = true,
}: {
  titre: string;
  description: string;
  /** Le verbe nu du bouton de confirmation (« Supprimer », « Réinitialiser »). */
  action: string;
  onConfirmer: () => void;
  /** Le bouton déclencheur, un seul élément (il reçoit `asChild`). */
  children: ReactNode;
  /** LE BOUTON QUI DÉTRUIT EST ROUGE, comme dans les fenêtres de
   *  suppression des fiches, et non de la teinte du bouton principal
   *  (« Enregistrer »). Tous les usages actuels détruisent (d'où le
   *  défaut) ; `false` pour un geste qui se confirme sans rien perdre. */
  destructif?: boolean;
}) {
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>{children}</AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{titre}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Annuler</AlertDialogCancel>
          <AlertDialogAction
            onClick={onConfirmer}
            className={destructif ? "bg-destructive text-destructive-foreground hover:bg-destructive/90" : undefined}
          >
            {action}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
