/**
 * L'utilisateur connecté et son rôle groupe.
 *
 * Un écran réservé au pilote du groupe ne s'affiche pas aux autres
 * conseillers : ils ne découvrent pas le refus au premier enregistrement.
 *
 * Ce hook décide ce qu'on **montre**, jamais ce qu'on **autorise** : chaque
 * écriture reste gardée au serveur. Un front qui masque un bouton ne protège
 * rien, il évite juste de promettre un geste impossible.
 */
import { createContext, useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import { moi, type Moi } from "@/lib/api";

/** Fabrique de la clé de cache de /moi : seule source, les invalidations
 *  (useReglages) passent par elle. */
export const cleMoi = () => ["moi"] as const;

export function useMoi() {
  return useQuery<Moi>({
    queryKey: cleMoi(),
    queryFn: moi,
    // L'identité ne change pas pendant une session : inutile de la redemander
    // à chaque retour d'onglet, et toute garde d'écran l'attend.
    staleTime: Infinity,
  });
}

/**
 * L'utilisateur connecté TEL QUE LE CACHE LE PORTE, sans appel propre :
 * l'en-tête de l'application (`AppLayout`) charge `/moi` sur chaque écran.
 * Sert aux écrans qui décident d'un geste à montrer sans ajouter une
 * requête ; tant que rien n'est en cache, rien
 * n'est su, et l'écran montre le geste que le serveur tranchera.
 */
export function useMoiEnCache(): Moi | undefined {
  return useQuery<Moi>({
    queryKey: cleMoi(),
    queryFn: moi,
    enabled: false,
    staleTime: Infinity,
  }).data;
}

/**
 * Trois états, jamais deux : administrateur, non administrateur, et pas encore
 * su. Répondre « non » pendant le chargement ferait clignoter un écran de refus
 * à chaque ouverture.
 */
export function useEstAdminGroupe(): { estAdmin: boolean; chargement: boolean } {
  const { data, isPending } = useMoi();
  return { estAdmin: data?.role_global === "admin_groupe", chargement: isPending };
}

/**
 * Le dossier client s'écrit-il ? La capacité
 * que sert `/moi` (`ecrit_les_dossiers`), calculée par la garde du serveur :
 * le responsable conformité consulte le cabinet sans en réécrire les dossiers.
 * Vrai tant que rien n'est su, comme `creationPermise` : un conseiller ne voit
 * pas ses boutons disparaître une fraction de seconde à chaque ouverture, et
 * le serveur tranche de toute façon.
 *
 * LE DOSSIER OUVERT L'EMPORTE : la fiche (personne,
 * société) sert `peut_ecrire`, calculé par la
 * garde sur CE dossier. Un conseiller qui lit la fiche d'un confrère (cumul
 * conformité, titulaire d'un autre cabinet) écrit ailleurs, `/moi` dit vrai,
 * et les boutons échoueraient en 404. Ordre : le signal passé par l'écran qui
 * charge le dossier, puis celui que pose `EcritureDuDossier` au-dessus des
 * sections, puis `/moi`.
 */
export const EcritureDuDossier = createContext<boolean | undefined>(undefined);

export function useEcritureDossier(peutEcrire?: boolean): boolean {
  const duDossier = useContext(EcritureDuDossier);
  const capacite = useMoiEnCache()?.ecrit_les_dossiers !== false;
  return peutEcrire ?? duDossier ?? capacite;
}

/**
 * L'IA (Mistral) est-elle utilisable ? `ia_disponible` de `/moi`, tel que le
 * cache le porte. Vrai tant que rien n'est su, ou si le serveur ne sert pas
 * le champ : le geste part, et le 409 `mistral_non_configure` fait foi.
 */
export function useIaDisponible(): boolean {
  return useMoiEnCache()?.ia_disponible !== false;
}
