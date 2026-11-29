/**
 * Compte Yousign du cabinet. Même patron que les réglages
 * (`useReglages.ts`) : le PUT et le test rendent l'état à jour, écrit
 * tel quel au cache ; le DELETE invalide.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  enregistrerCompteYousign, lireCompteYousign, supprimerCompteYousign,
  testerCompteYousign,
} from "@/lib/api-yousign";

const cleCompteYousign = ["reglages", "yousign"] as const;

export function useCompteYousign() {
  return useQuery({
    queryKey: cleCompteYousign,
    queryFn: lireCompteYousign,
    // 409 `aucun_cabinet` : état stable du rattachement, inutile de
    // marteler le serveur (même choix que la boîte Google).
    retry: false,
  });
}

export function useEnregistrerCompteYousign() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: enregistrerCompteYousign,
    onSuccess: (data) => qc.setQueryData(cleCompteYousign, data),
    // Le mot de passe transite dans les `variables` de cette mutation : sans
    // `gcTime: 0`, il resterait en mémoire (cache de mutation) jusqu'à 5
    // minutes après le `reset()` posé côté carte.
    gcTime: 0,
  });
}

export function useTesterCompteYousign() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: testerCompteYousign,
    onSuccess: (data) => qc.setQueryData(cleCompteYousign, data),
  });
}

export function useSupprimerCompteYousign() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: supprimerCompteYousign,
    onSuccess: () => qc.invalidateQueries({ queryKey: cleCompteYousign }),
  });
}
