/**
 * Palette de recherche globale (Cmd+K / Ctrl+K), montée une fois dans
 * AppLayout. La sélection navigue vers la fiche (prospect,
 * client) ou l'onglet CRM adapté au statut (lead : pas de fiche routée).
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList,
} from "@/components/ui/command";
import type { ElementRecherche } from "@/lib/api-types";
import { useRechercheCrm } from "@/hooks/useCrm";
import { nomComplet } from "@/lib/noms";
import { cheminFiche } from "@/lib/chemins";

const LIBELLE_STATUT: Record<ElementRecherche["statut"], string> = {
  lead: "Lead", prospect: "Prospect", client: "Client",
};
const COULEUR_STATUT: Record<ElementRecherche["statut"], string> = {
  lead: "marque-badge-info", prospect: "marque-badge-warning", client: "marque-badge-success",
};

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function CommandPalette({ open, onOpenChange }: Props) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 200);
    return () => clearTimeout(t);
  }, [query]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      // Sans ceci, `debounced` garde l'ancien terme le temps du debounce
      // (200ms) à la réouverture, et la query s'exécute brièvement dessus.
      setDebounced("");
    }
  }, [open]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        onOpenChange(!open);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, onOpenChange]);

  const rechercheQ = useRechercheCrm(debounced, open);
  const elements = rechercheQ.data?.elements ?? [];

  const selectionner = (element: ElementRecherche) => {
    onOpenChange(false);
    /* Le chemin PARTAGÉ (`lib/chemins`) et non une copie : une copie
       renverrait un lead sur l'onglet du CRM, alors qu'il a sa fiche. Deux
       endroits qui décident du même chemin, c'est un
       endroit de trop. */
    navigate(cheminFiche(element.statut, element.id));
  };

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} shouldFilter={false}>
      <CommandInput
        placeholder="Rechercher un lead, un prospect, un client…"
        value={query}
        onValueChange={setQuery}
      />
      <CommandList>
        {debounced.length === 0 && <CommandEmpty>Tapez pour rechercher.</CommandEmpty>}
        {/* Trois états distincts : chercher, échec,
            vide. Une liste muette pendant le fetch, ou « Aucun résultat. »
            sur une panne, laisseraient croire à une base vide. */}
        {debounced.length > 0 && rechercheQ.isError && (
          <CommandEmpty>La recherche a échoué : réessayez dans un instant.</CommandEmpty>
        )}
        {debounced.length > 0 && !rechercheQ.isError && rechercheQ.isFetching
          && elements.length === 0 && <CommandEmpty>Recherche…</CommandEmpty>}
        {debounced.length > 0 && !rechercheQ.isError && !rechercheQ.isFetching
          && elements.length === 0 && <CommandEmpty>Aucun résultat.</CommandEmpty>}
        {elements.length > 0 && (
          <CommandGroup heading="Personnes">
            {elements.map((element) => (
              <CommandItem
                key={element.id}
                value={element.id}
                onSelect={() => selectionner(element)}
                className="gap-2"
              >
                <span className="flex-1">{nomComplet(element.prenom, element.nom)}</span>
                <span className={`marque-badge ${COULEUR_STATUT[element.statut]} text-xs`}>
                  {LIBELLE_STATUT[element.statut]}
                </span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
      </CommandList>
    </CommandDialog>
  );
}
