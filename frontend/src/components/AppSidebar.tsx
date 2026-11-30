import { Users, Settings, ChevronLeft, Building, FileSignature } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { NavLink } from "@/components/NavLink";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Link, useLocation } from "react-router-dom";
import logo from "@/assets/logo.svg";
import { NOM_APPLICATION } from "@/components/commun/IdentiteApplication";

import {
  Sidebar,
  SidebarContent,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarHeader,
  SidebarFooter,
  useSidebar,
} from "@/components/ui/sidebar";

const crmNav = [
  { title: "CRM & prospection", url: "/crm", icon: Users },
  { title: "Suivi des signatures", url: "/suivi-signatures", icon: FileSignature },
];

const systemeNav = [
  { title: "Mon cabinet", url: "/mon-cabinet", icon: Building },
];

/**
 * Le libellé d'un lien de navigation : **masqué à l'œil, jamais au clavier**.
 *
 * Barre repliée, les onze liens de la barre latérale étaient onze `<a>` sans
 * texte, sans `title`, sans `aria-label` et sans `sr-only` : le libellé était
 * retiré du DOM, pas masqué. Un lecteur d'écran, et la tabulation avec lui,
 * traversaient onze arrêts anonymes - de `/` à `/mon-cabinet`, c'est-à-dire
 * toute la navigation de l'application.
 *
 * `sr-only` sort le mot du flux sans le sortir de l'arbre d'accessibilité :
 * la barre garde sa largeur d'icône, le lien retrouve son nom. L'infobulle
 * Radix (`tooltip` sur `SidebarMenuButton`) reste ce qu'elle était, un confort
 * de survol ; elle n'a jamais nommé le lien pour autre chose qu'une souris.
 */
function LibelleNav({ collapsed, children }: { collapsed: boolean; children: ReactNode }) {
  return <span className={collapsed ? "sr-only" : undefined}>{children}</span>;
}

export function AppSidebar() {
  const { state, toggleSidebar, isMobile, setOpenMobile } = useSidebar();
  // Sur mobile, le panneau est une feuille de 288 px : l'état replié du
  // bureau n'y a pas de sens, il y retirait tous les libellés.
  const collapsed = state === "collapsed" && !isMobile;
  const location = useLocation();
  const currentPath = location.pathname;
  // Toute navigation referme la feuille mobile, sinon elle restait ouverte
  // par-dessus l'écran qu'on venait de choisir. `key` change aussi quand on
  // touche le lien de l'écran courant.
  useEffect(() => {
    setOpenMobile(false);
  }, [location.key, setOpenMobile]);
  const entreesSysteme = systemeNav;

  // Comparaison par segment d'URL, pas par préfixe de caractères : avec
  // `startsWith`, `/admin-financier` allumait aussi « Administration »
  // (`/admin`), et deux entrées du menu paraissaient courantes en même temps.
  const isActive = (path: string) =>
    path === "/"
      ? currentPath === "/"
      : currentPath === path || currentPath.startsWith(`${path}/`);

  return (
    <Sidebar collapsible="icon">
      {/* Le logo textuel de l'application : il mène à l'accueil (le CRM). */}
      <SidebarHeader className="p-3">
        <Tooltip>
          <TooltipTrigger asChild>
            <Link
              to="/"
              aria-label={`Accueil ${NOM_APPLICATION}`}
              className="group/logo mx-auto flex h-10 w-10 items-center justify-center rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring"
            >
              <img
                src={logo}
                alt=""
                className="h-7 w-7 opacity-90 transition-[opacity,transform] duration-150 ease-out group-hover/logo:scale-110 group-hover/logo:opacity-100 group-active/logo:scale-100 motion-reduce:[transition-property:opacity] motion-reduce:group-hover/logo:scale-100"
              />
            </Link>
          </TooltipTrigger>
          <TooltipContent side="right">{NOM_APPLICATION}</TooltipContent>
        </Tooltip>
      </SidebarHeader>

      <SidebarContent>
        {/* CRM. Libellés de groupe à 60 % : à 40 % et 10 px, ils faisaient
            2,9:1 sur le vert du rail, sous le lisible ; à 60 %, 4,6:1. En
            12 px (règle typo-micro : pas de texte sous 12 px). */}
        <SidebarGroup>
          <SidebarGroupLabel className="text-sidebar-foreground/60 text-xs uppercase tracking-wider">
            CRM
          </SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {crmNav.map((item) => (
                <SidebarMenuItem key={item.title}>
                  <SidebarMenuButton asChild isActive={isActive(item.url)} tooltip={item.title}>
                    <NavLink to={item.url} activeClassName="text-sidebar-primary font-medium">
                      <item.icon className="h-4 w-4" />
                      <LibelleNav collapsed={collapsed}>{item.title}</LibelleNav>
                    </NavLink>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel className="text-sidebar-foreground/60 text-xs uppercase tracking-wider">
            Système
          </SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {entreesSysteme.map((item) => (
                <SidebarMenuItem key={item.title}>
                  <SidebarMenuButton
                    asChild
                    isActive={isActive(item.url)}
                    tooltip={item.title}
                  >
                    <NavLink
                      to={item.url}
                      activeClassName="text-sidebar-primary font-medium"
                    >
                      <item.icon className="h-4 w-4" />
                      <LibelleNav collapsed={collapsed}>{item.title}</LibelleNav>
                    </NavLink>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      {/* `p-2`, LA MÊME MARGE QUE LES GROUPES au-dessus : en `p-3`, l'entrée
          Réglages se posait 4 px plus à droite que les dix autres icônes du rail
          replié (x=12 contre x=8) et frôlait le bord (3 px à droite contre 7).
          La seule entrée du pied n'était « pas comme les autres » parce que son
          conteneur ne l'était pas. */}
      <SidebarFooter className="p-2">
        {!collapsed && (
          /* L'icône rétrécit à l'appui, comme celles du rail : transform
             seul, 150 ms ; rien sous mouvement réduit. */
          <button
            onClick={toggleSidebar}
            className="group/reduire flex h-7 items-center gap-2 text-xs text-sidebar-foreground/70 hover:text-sidebar-foreground transition-colors w-full px-2 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-ring"
          >
            <ChevronLeft className="h-3.5 w-3.5 transition-transform duration-150 ease-out group-active/reduire:scale-90 motion-reduce:group-active/reduire:scale-100" />
            <span>Réduire</span>
          </button>
        )}
        {/* Réglages, tout en bas du rail, hors de la barre du haut. Visible
            aussi replié, icône seule. */}
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild isActive={isActive("/reglages")} tooltip="Réglages">
              <NavLink
                to="/reglages"
                activeClassName="text-sidebar-primary font-medium"
              >
                <Settings className="h-4 w-4" />
                <LibelleNav collapsed={collapsed}>Réglages</LibelleNav>
              </NavLink>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
    </Sidebar>
  );
}
