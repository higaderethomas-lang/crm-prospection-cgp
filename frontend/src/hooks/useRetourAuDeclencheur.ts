import * as React from "react";

/* LE FOCUS REVIENT AU DÉCLENCHEUR.
   Les fenêtres et les confirmations de l'app sont en `open` contrôlé, sans
   `DialogTrigger` ni `AlertDialogTrigger` : Radix ne connaît pas leur bouton
   et, à la fermeture, ne rend le focus à personne (il retombait sur le
   `body`, et le Tab suivant partait dans la barre latérale). `onOpenAutoFocus`
   part AVANT que le piège de focus ne se pose : l'élément qui a alors le
   focus est celui qui a ouvert. Pas au rendu : le contenu est rendu fenêtre
   fermée, au chargement de l'écran. Une fenêtre à `Trigger` garde le
   comportement de Radix : son déclencheur est ce même élément. Partagé par
   `DialogContent` et `AlertDialogContent`. */
export function useRetourAuDeclencheur(
  onOpenAutoFocus?: (event: Event) => void,
  onCloseAutoFocus?: (event: Event) => void,
) {
  const declencheur = React.useRef<HTMLElement | null>(null);
  return {
    onOpenAutoFocus: (event: Event) => {
      declencheur.current = document.activeElement as HTMLElement | null;
      onOpenAutoFocus?.(event);
    },
    onCloseAutoFocus: (event: Event) => {
      onCloseAutoFocus?.(event);
      if (event.defaultPrevented) return;
      const cible = declencheur.current;
      if (cible && cible !== document.body && cible.isConnected) {
        event.preventDefault();
        cible.focus({ preventScroll: true });
      }
    },
  };
}
