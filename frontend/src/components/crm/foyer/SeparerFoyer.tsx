/**
 * SÉPARER LE FOYER, DEPUIS L'EN-TÊTE DE L'ÉCRAN UNIQUE : `DELETE
 * /personnes/{id}/foyer` défait le foyer des deux membres et rend à chacun sa
 * fiche. Le geste dégèle la fiche montrée (`GesteFoyerContext`) et périme le
 * foyer : l'écran se relit sur la personne de l'URL, seule.
 *
 * La carte « Situation familiale » garde son propre détachement, ligne par
 * ligne.
 *
 * Pas de bouton à côté de l'indicateur d'enregistrement. Le geste part du menu
 * « … » de l'en-tête (`MenuActionsFiche`), qui ouvre cette confirmation.
 */
import { useMutation } from "@tanstack/react-query";

import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { detacherFoyer } from "@/lib/api-base-client";
import { useInvaliderFoyer } from "@/hooks/useFoyer";

export function SeparerFoyer({ personneId, ouvert, surOuvert, surFermetureFocus }: {
  personneId: string;
  ouvert: boolean;
  surOuvert: (ouvert: boolean) => void;
  /** Où rendre le focus à la fermeture : le bouton du menu qui l'a ouverte. */
  surFermetureFocus?: (evenement: Event) => void;
}) {
  const invalider = useInvaliderFoyer();
  const { compteRendu, refus } = useCompteRendu();
  const separer = useMutation({
    mutationFn: () => detacherFoyer(personneId),
    onSuccess: () => invalider(),
    onError: (e) => refus(e, "La séparation du foyer a échoué."),
  });
  return (
    <>
      <AlertDialog open={ouvert} onOpenChange={surOuvert}>
        <AlertDialogContent onCloseAutoFocus={surFermetureFocus}>
          <AlertDialogHeader>
            <AlertDialogTitle>Séparer le foyer ?</AlertDialogTitle>
            <AlertDialogDescription>
              Deux fiches séparées ; les biens communs restent en entier sur chacune ; les documents signés par les deux restent sur les deux.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Annuler</AlertDialogCancel>
            <AlertDialogAction onClick={() => separer.mutate()}>Séparer</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <CompteRendu valeur={compteRendu} />
    </>
  );
}
