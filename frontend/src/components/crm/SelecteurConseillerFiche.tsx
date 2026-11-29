/**
 * Sélecteur de conseiller de la fiche.
 *
 * Né en production : les personnes importées sans conseiller
 * n'appartenaient à personne, le dashboard scopé conseiller restait vide,
 * et seul le drawer des LEADS savait réassigner. Ici le chemin vaut pour
 * tout statut (prospect, client, lead) : la fiche est partagée.
 * Discret dans l'en-tête, sous le nom : une affectation, pas un geste du
 * quotidien.
 */
import { useState } from "react";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { nomComplet } from "@/lib/noms";
import { useReassignerConseiller, useReferentielConseillers } from "@/hooks/useCrm";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";

const NON_ASSIGNE = "non-assigne";

export function SelecteurConseillerFiche({ personneId, conseillerId }: {
  personneId: string;
  conseillerId: string | null;
}) {
  /* LE REFUS SE LIT ICI : un toast serait muet (aucun Toaster monté), le
     menu reviendrait à sa valeur d'avant sans que rien n'explique pourquoi. */
  const { compteRendu, refus } = useCompteRendu();
  const conseillersQ = useReferentielConseillers();
  const reassigner = useReassignerConseiller(personneId);
  // Référentiel en chargement ou en erreur : sans ce verrou, le trigger était
  // Vide et le menu réduit à « Non assigné » : un clic de curiosité désassignait
  // Pour de vrai.
  const referentielIndisponible = conseillersQ.isLoading || conseillersQ.isError;
  // Le responsable conformité lit l'affectation, il ne la change pas.
  const ecritureDossier = useEcritureDossier();

  /* UN CHOIX DANS LE MENU NE RÉASSIGNE PLUS. Le
     menu réassignait sur `onValueChange` : une flèche ou un clic de travers
     faisait passer la fiche dans le portefeuille d'un autre, sans retour
     arrière visible. Le choix est retenu, la confirmation nomme qui reçoit
     la fiche ; le menu garde l'affectation courante tant qu'elle n'a pas
     changé au serveur. */
  const [cible, setCible] = useState<{ id: string | null; nom: string } | null>(null);
  const changer = (valeur: string) => {
    if (valeur === NON_ASSIGNE) {
      setCible({ id: null, nom: "" });
      return;
    }
    const conseiller = (conseillersQ.data ?? []).find((c) => c.id === valeur);
    setCible({
      id: valeur,
      nom: conseiller ? nomComplet(conseiller.prenom, conseiller.nom) : "",
    });
  };
  const confirmer = () => {
    if (!cible) return;
    reassigner.mutate(cible.id, {
      onError: (erreur) =>
        refus(erreur, "Réassignation impossible."),
    });
    setCible(null);
  };

  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <CompteRendu valeur={compteRendu} className="w-full order-last" />
      <span>Conseiller</span>
      <Select
        value={conseillerId ?? NON_ASSIGNE}
        onValueChange={changer}
        disabled={reassigner.isPending || referentielIndisponible || !ecritureDossier}
      >
        <SelectTrigger
          aria-label="Conseiller de la fiche"
          className="h-7 w-auto gap-1.5 border-none bg-transparent px-1.5 text-xs font-medium text-foreground shadow-none"
        >
          {conseillersQ.isError ? (
            <span className="text-muted-foreground">
              Conseillers indisponibles
            </span>
          ) : conseillersQ.isLoading ? (
            <span className="text-muted-foreground">Chargement…</span>
          ) : (
            <SelectValue placeholder="Non assigné" />
          )}
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={NON_ASSIGNE}>Non assigné</SelectItem>
          {(conseillersQ.data ?? []).map((conseiller) => (
            <SelectItem key={conseiller.id} value={conseiller.id}>
              {nomComplet(conseiller.prenom, conseiller.nom)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <AlertDialog open={cible !== null} onOpenChange={(ouvert) => { if (!ouvert) setCible(null); }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {cible?.id ? `Confier la fiche à ${cible.nom} ?` : "Retirer le conseiller de la fiche ?"}
            </AlertDialogTitle>
            {/* Lue des lecteurs d'écran seulement :
                `aria-describedby={undefined}` ne fait pas taire l'AlertDialog de
                Radix, qui exige une description ; le titre suffit à l'oeil. */}
            <AlertDialogDescription className="sr-only">
              {cible?.id
                ? `La fiche et ses opportunités en cours passent à ${cible.nom}.`
                : "La fiche et ses opportunités en cours restent sans conseiller."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Annuler</AlertDialogCancel>
            <AlertDialogAction onClick={confirmer}>Réassigner</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
