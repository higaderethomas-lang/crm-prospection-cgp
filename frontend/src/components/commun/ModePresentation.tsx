/**
 * MODE « PRÉSENTATION CLIENT » : avant de tourner l'écran vers le client, le
 * CGP masque en un clic tout ce qui est interne (statuts et étapes, notes,
 * champs commentaire, complétude, menu « … ») ; un second clic réaffiche tout.
 *
 * LA FICHE RESTE MODIFIABLE :
 * la présentation masque les notions commerciales et les annotations
 * internes, rien d'autre. Les champs se saisissent, les fenêtres gardent
 * Enregistrer et Annuler, les gestes d'ajout et de retrait restent : pas de
 * lecture seule (`ui/champ-en-lecture`, « Fermer » seul, gestes masqués).
 *
 * Un état d'écran, posé par la fiche (`FicheClient`) : il ne s'écrit jamais
 * dans le bilan. Il est gardé pour l'onglet du navigateur (`sessionStorage`) :
 * ouvrir la fiche du conjoint ou d'une société remonte l'écran, et le mode
 * ne doit pas se couper devant le client. Les composants qu'il masque le lisent ici plutôt que par
 * une prop descendue d'étiquette en étiquette. Sans fournisseur (fiche
 * société, autres écrans), il vaut `false` : rien ne se masque.
 */
import { createContext, useContext, useEffect, type ReactNode } from "react";
import { Eye, EyeOff } from "lucide-react";

import { Button } from "@/components/ui/button";

export const ModePresentationContext = createContext(false);

/** Ce que la fiche pose autour d'elle : ce qui est interne se masque
 *  (`useModePresentation`) ; la saisie, elle, reste ouverte. */
export function FournisseurPresentation({ actif, children }: { actif: boolean; children: ReactNode }) {
  return <ModePresentationContext.Provider value={actif}>{children}</ModePresentationContext.Provider>;
}

export function useModePresentation(): boolean {
  return useContext(ModePresentationContext);
}

/** La fiche signale à la mise en page
 *  (`AppLayout`) que la présentation est active ; la mise en page retire alors
 *  le rail de l'application (Administration financière, Contrôle conformité)
 *  et les gestes internes de sa barre. Un signal et non la clé de session :
 *  la clé survit à la sortie de la fiche, le rail doit revenir sur la liste. */
export const SignalPresentationContext = createContext<(actif: boolean) => void>(() => {});

export function useSignalerPresentation(actif: boolean): void {
  const signaler = useContext(SignalPresentationContext);
  useEffect(() => {
    signaler(actif);
    return () => signaler(false);
  }, [actif, signaler]);
}

const CLE = "crm.presentation-client";

/** Stockage indisponible (navigation privée, données bloquées) : mode coupé. */
export function lirePresentation(): boolean {
  try {
    return window.sessionStorage.getItem(CLE) === "1";
  } catch {
    return false;
  }
}

export function ecrirePresentation(actif: boolean): void {
  try {
    if (actif) window.sessionStorage.setItem(CLE, "1");
    else window.sessionStorage.removeItem(CLE);
  } catch {
    // Sans stockage, le mode vaut pour cet écran seulement.
  }
}

/** Le seul interrupteur de l'écran, en haut de la fiche. */
export function BoutonPresentation({ actif, surBasculer }: { actif: boolean; surBasculer: () => void }) {
  return (
    <Button
      type="button" variant={actif ? "default" : "outline"} size="sm"
      className="h-8 gap-1.5 text-xs" aria-pressed={actif} onClick={surBasculer}
      title={actif ? "Réafficher les informations internes" : "Masquer les informations internes avant de montrer l'écran au client"}
    >
      {actif ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
      Présentation client
    </Button>
  );
}
