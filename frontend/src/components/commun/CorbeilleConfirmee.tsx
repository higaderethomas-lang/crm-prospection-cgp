/**
 * LA CORBEILLE DE LA FICHE : grise partout, jamais rouge, et la même
 * confirmation que les actifs :
 * « Supprimer cet actif ? Annuler / Supprimer ». Seul le bouton de la fenêtre
 * de confirmation peut porter le geste destructif ; l'icône qui l'ouvre reste
 * discrète.
 */
import { useRef, useState, type ReactNode } from "react";
import { Trash2 } from "lucide-react";

import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
  AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { replierLigne } from "@/lib/mouvement";
import { cn } from "@/lib/utils";

/** « Supprimer cet actif ? Annuler / Supprimer ». */
export function ConfirmationSuppression({
  ouverte, surFermer, surConfirmer, focusApres, question = "Supprimer cet actif ?", detail, action = "Supprimer",
}: {
  ouverte: boolean; surFermer: () => void; surConfirmer: () => void;
  /** Le focus à la fermeture, quand l'appelant en décide (après une suppression) :
   *  `true` s'il l'a posé, et Radix ne le rend plus au déclencheur. */
  focusApres?: () => boolean;
  /** La question posée (« Supprimer ce crédit ? »). */
  question?: string;
  /** Une phrase sous la question, quand le geste a une conséquence à dire. */
  detail?: ReactNode;
  /** Le mot du bouton qui confirme (« Détacher »). */
  action?: string;
}) {
  return (
    <AlertDialog open={ouverte} onOpenChange={(o) => { if (!o) surFermer(); }}>
      <AlertDialogContent className="max-w-sm" onCloseAutoFocus={(e) => { if (focusApres?.()) e.preventDefault(); }}>
        <AlertDialogHeader>
          <AlertDialogTitle>{question}</AlertDialogTitle>
          {detail && <AlertDialogDescription>{detail}</AlertDialogDescription>}
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Annuler</AlertDialogCancel>
          <AlertDialogAction onClick={surConfirmer}>{action}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

/** Le bouton corbeille gris et sa confirmation. `replier` : la ligne
 *  (`[data-ligne]`) se replie au lieu de sauter. */
export function CorbeilleConfirmee({
  libelle, question, detail, action, surConfirmer, className, disabled, title = "Supprimer", replier = false, children,
}: {
  /** Le nom accessible du bouton (« Supprimer l'objectif Retraite »). */
  libelle: string;
  question: string;
  detail?: ReactNode;
  action?: string;
  surConfirmer: () => void;
  /** La taille du bouton (« h-8 w-8 » par défaut). */
  className?: string;
  disabled?: boolean;
  title?: string;
  replier?: boolean;
  /** L'icône, quand elle n'est pas la corbeille seule (un sablier pendant l'envoi). */
  children?: ReactNode;
}) {
  const [ouverte, setOuverte] = useState(false);
  const bouton = useRef<HTMLButtonElement>(null);
  return (
    <>
      <Button
        ref={bouton} type="button" size="icon" variant="ghost"
        className={cn("h-8 w-8 shrink-0 text-muted-foreground", className)}
        aria-label={libelle} title={title} disabled={disabled}
        onClick={() => setOuverte(true)}
      >
        {children ?? <Trash2 className="h-3.5 w-3.5" />}
      </Button>
      <ConfirmationSuppression
        ouverte={ouverte} surFermer={() => setOuverte(false)} question={question} detail={detail} action={action}
        surConfirmer={() => {
          setOuverte(false);
          if (replier) replierLigne(bouton.current);
          surConfirmer();
        }}
      />
    </>
  );
}
