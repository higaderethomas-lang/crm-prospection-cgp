import { useRef, useState } from "react";
import { Search } from "lucide-react";
import { SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar";
import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { AppSidebar } from "@/components/AppSidebar";
import { CommandPalette } from "@/components/CommandPalette";
import { Outlet } from "react-router-dom";
import { useMoi } from "@/hooks/useMoi";
import { nomComplet } from "@/lib/noms";
import { Cloche } from "@/components/Cloche";
import { SignalPresentationContext } from "@/components/commun/ModePresentation";
import { FocusCadre } from "@/hooks/useFocusCadre";

export default function AppLayout() {
  const [rechercheOuverte, setRechercheOuverte] = useState(false);
  const { data: moiConnecte } = useMoi();
  /* En « Présentation client », la fiche le signale ; le rail et les gestes
     internes de la barre (guide, alertes de conformité) se retirent devant le
     client. */
  const [presentation, setPresentation] = useState(false);
  /* Le cadre qui défile a le focus à l'arrivée sur un écran, Espace et
     PageDown défilent sans clic préalable. */
  const cadre = useRef<HTMLElement>(null);

  return (
    <SidebarProvider defaultOpen={false}>
      {/* `marque-atmosphere` : le dégradé atmosphérique couvre toute l'app,
          sidebar comprise ; c'est lui que les surfaces de verre (sidebar,
          colonnes, capsules) laissent transparaître. */}
      {/* LE CADRE DÉFILE, PAS LA FENÊTRE :
          la coque tient la hauteur de l'écran (`h-svh`) et seul `main` défile.
          Avec `min-h-screen`, `main` grandirait avec la page et la fenêtre
          défilerait à sa place : son `overflow-auto` en fait pourtant le
          cadre de référence de tout `sticky` du contenu, qui resterait alors
          accroché à un cadre immobile (menus de fiche, rail des réglages,
          tous écrits « collés dans le `main` qui défile »). L'en-tête reste à
          l'écran. À l'impression, la page reprend sa hauteur. */}
      <div className="flex h-svh w-full overflow-hidden marque-atmosphere print:h-auto print:overflow-visible">
        {!presentation && <AppSidebar />}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {/* `solide:` : barre pleine et sans flou quand le
              système demande moins de transparence. */}
          <header className="h-14 flex items-center border-b border-[color:var(--verre-bord)] bg-card/55 backdrop-blur-md solide:bg-card solide:backdrop-blur-none px-4 gap-4 shrink-0">
            {!presentation && <SidebarTrigger />}
            <div className="flex-1" />
            {/* Barre allégée : la loupe, la cloche des alertes (échéances de
                la conformité du cabinet) et la photo, rien d'autre. Réglages
                vit au pied du rail ; mot de passe et déconnexion sont dans la
                page Réglages. */}
            <div className="flex items-center gap-3">
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-11 w-11"
                    aria-label="Rechercher (Cmd+K)"
                    onClick={() => setRechercheOuverte(true)}
                  >
                    <Search className="h-4 w-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Rechercher (Cmd+K)</TooltipContent>
              </Tooltip>
              {!presentation && <Cloche />}
              {/* La photo du conseiller, et rien quand il n'en a pas. C'est
                  celle de la signature de mail, servie sur `/moi`. */}
              {moiConnecte?.photo_url && (
                <img
                  src={moiConnecte.photo_url}
                  alt={nomComplet(moiConnecte.prenom, moiConnecte.nom)}
                  title={nomComplet(moiConnecte.prenom, moiConnecte.nom)}
                  className="h-8 w-8 rounded-full object-cover"
                />
              )}
            </div>
          </header>
          {/* `tabIndex={-1}` : focusable par le code (`useFocusCadre`), hors de
              l'ordre de tabulation ; pas d'anneau, ce n'est pas une commande. */}
          <main className="min-h-0 flex-1 overflow-auto p-6 outline-none print:overflow-visible" ref={cadre} tabIndex={-1}>
            <SignalPresentationContext.Provider value={setPresentation}>
              <Outlet />
            </SignalPresentationContext.Provider>
          </main>
        </div>
      </div>
      <FocusCadre cadre={cadre} />
      <CommandPalette open={rechercheOuverte} onOpenChange={setRechercheOuverte} />
    </SidebarProvider>
  );
}
