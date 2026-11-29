/**
 * Les créneaux de l'agenda Google du conseiller.
 *
 * UNE SEMAINE À LA FOIS : la grille montre
 * lundi-dimanche, et le serveur ne fait qu'un appel Google pour les sept.
 * La grille s'ouvre avant que la date soit choisie - c'est même sa raison
 * d'être : voir la semaine POUR choisir.
 */
import { useQuery } from "@tanstack/react-query";
import { lireCreneaux, type CreneauxDeLaPlage } from "@/lib/api-agenda";

/** Clé de cache par plage ISO et par conseiller lu (vide : soi-même). */
const cleCreneauxAgenda = (du: string, au: string, conseillerId = "") =>
  ["agenda", "creneaux", du, au, conseillerId] as const;

/** `du`/`au` nuls : aucune semaine affichée, rien n'est demandé à Google.
 *  `conseillerId` : planifier POUR un confrère, sa grille à lui. */
export function useCreneauxAgenda(
  du: string | null, au: string | null, conseillerId?: string | null,
) {
  return useQuery<CreneauxDeLaPlage>({
    queryKey: cleCreneauxAgenda(du ?? "", au ?? "", conseillerId ?? ""),
    queryFn: () => (conseillerId
      ? lireCreneaux(du as string, au as string, conseillerId)
      : lireCreneaux(du as string, au as string)),
    enabled: !!du && !!au,
    // L'agenda du conseiller bouge pendant qu'il tient la modale (un
    // collègue pose un rendez-vous) : court, mais pas rechargé à chaque
    // aller-retour entre deux semaines déjà vues.
    staleTime: 60_000,
    // La lecture ne refuse jamais : un échec ici est un incident
    // réseau, et la date se saisit à la main. Inutile d'insister.
    retry: false,
  });
}
