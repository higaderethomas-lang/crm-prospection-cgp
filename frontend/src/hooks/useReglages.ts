/**
 * Réglages personnels de l'utilisateur connecté.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  lireCleMistral,
  lireConsommationIA,
  poserCleMistral,
  supprimerCleMistral,
  testerCleMistral,
  activerEnvoisGoogle,
  couperEnvoisGoogle,
  deconnecterBoiteGoogle,
  lireReglagesMailsRdv,
  lireStatutBoiteGoogle,
  poserModeleMail,
  poserSignatureMail,
  poserSignatureStructuree,
  reinitialiserModeleMail,
  enregistrerParametresBilan,
  lireParametresBilanPlateforme,
  enregistrerParametresBilanPlateforme,
  lireSeuilsLcbft,
  enregistrerSeuilsLcbft,
  reinitialiserSignatureMail,
  supprimerSignatureStructuree,
  televerserImageSignature,
} from "@/lib/api-reglages";
import type { ModeleMail, SignatureMail } from "@/lib/api-reglages";
import type { ReferentielBilan } from "@/lib/bilan-revenus";
import { CLE_REFERENTIEL_BILAN } from "@/hooks/useBilan";
import { cleMoi } from "@/hooks/useMoi";

/** Fabrique des clés de cache des réglages personnels. */
export const clesReglages = {
  boiteGoogle: () => ["reglages", "boite-google"] as const,
  mailsRdv: () => ["reglages", "mails-rdv"] as const,
  seuilsLcbft: () => ["reglages", "seuils-lcbft"] as const,
  mistral: () => ["reglages", "mistral"] as const,
  consommationIA: (cabinetId: string | null) => ["reglages", "consommation-ia", cabinetId] as const,
};

/** Consommation Mistral estimée du périmètre. */
export function useConsommationIA(cabinetId: string | null) {
  return useQuery({
    queryKey: clesReglages.consommationIA(cabinetId),
    queryFn: () => lireConsommationIA(cabinetId),
    // Changer de cabinet garde l'écran (et le sélecteur) jusqu'à la réponse.
    placeholderData: keepPreviousData,
  });
}

/** Clé Mistral de l'installation. Poser, tester ou retirer la clé change
 *  `ia_disponible` de `/moi` : on le relit, les gestes d'IA suivent. */
export function useCleMistral() {
  return useQuery({
    queryKey: clesReglages.mistral(),
    queryFn: lireCleMistral,
  });
}

export function usePoserCleMistral() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: poserCleMistral,
    onSuccess: (data) => {
      qc.setQueryData(clesReglages.mistral(), data);
      qc.invalidateQueries({ queryKey: cleMoi() });
    },
  });
}

export function useSupprimerCleMistral() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: supprimerCleMistral,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: clesReglages.mistral() });
      qc.invalidateQueries({ queryKey: cleMoi() });
    },
  });
}

export function useTesterCleMistral() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: testerCleMistral,
    onSuccess: (data) => {
      qc.setQueryData(clesReglages.mistral(), data);
      qc.invalidateQueries({ queryKey: cleMoi() });
    },
  });
}

/* Boîte d'envoi Gmail */

export function useStatutBoiteGoogle() {
  return useQuery({
    queryKey: clesReglages.boiteGoogle(),
    queryFn: lireStatutBoiteGoogle,
    // 503 google_non_configure : état stable de l'installation, inutile
    // de marteler le serveur.
    retry: false,
  });
}

export function useDeconnecterBoiteGoogle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: deconnecterBoiteGoogle,
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: clesReglages.boiteGoogle() }),
  });
}

export function useActiverEnvoisGoogle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: activerEnvoisGoogle,
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: clesReglages.boiteGoogle() }),
  });
}

export function useCouperEnvoisGoogle() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: couperEnvoisGoogle,
    onSuccess: () =>
      qc.invalidateQueries({ queryKey: clesReglages.boiteGoogle() }),
  });
}

/* Signature et modèles de mails de rendez-vous */

/** Une seule requête sert l'écran de réglage ET la modale « Préparer le
 *  mail » : mêmes textes des deux côtés, par construction. */
export function useReglagesMailsRdv() {
  return useQuery({
    queryKey: clesReglages.mailsRdv(),
    queryFn: lireReglagesMailsRdv,
  });
}

/** Écrit la réponse d'une mutation dans le cache plutôt que d'invalider :
 *  le serveur rend déjà l'état résultant, un GET de plus ferait
 *  clignoter l'écran d'édition en cours de frappe. */
function ecrireSignature(qc: ReturnType<typeof useQueryClient>) {
  return (signature: SignatureMail) =>
    qc.setQueryData(clesReglages.mailsRdv(), (ancien: unknown) =>
      ancien ? { ...(ancien as object), signature } : ancien,
    );
}

function ecrireModele(qc: ReturnType<typeof useQueryClient>) {
  return (modele: ModeleMail) =>
    qc.setQueryData(clesReglages.mailsRdv(), (ancien: unknown) => {
      if (!ancien) return ancien;
      const etat = ancien as { modeles: ModeleMail[] };
      return {
        ...etat,
        modeles: etat.modeles.map((m) => (m.cle === modele.cle ? modele : m)),
      };
    });
}

export function usePoserSignatureMail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: poserSignatureMail,
    onSuccess: ecrireSignature(qc),
  });
}

export function useReinitialiserSignatureMail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: reinitialiserSignatureMail,
    onSuccess: ecrireSignature(qc),
  });
}

/* Signature structurée */

export function usePoserSignatureStructuree() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: poserSignatureStructuree,
    onSuccess: ecrireSignature(qc),
  });
}

export function useSupprimerSignatureStructuree() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: supprimerSignatureStructuree,
    onSuccess: ecrireSignature(qc),
  });
}

/** Le dépôt d'une image ne touche PAS le cache de la signature : l'URL
 *  rendue n'entre dans la signature qu'à l'enregistrement des champs. Un
 *  téléversement suivi d'un abandon ne doit rien changer à ce qui signe
 *  les mails. */
export function useTeleverserImageSignature() {
  return useMutation({ mutationFn: televerserImageSignature });
}

export function usePoserModeleMail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: poserModeleMail,
    onSuccess: ecrireModele(qc),
  });
}

export function useReinitialiserModeleMail() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: reinitialiserModeleMail,
    onSuccess: ecrireModele(qc),
  });
}

/** Les seuils LCB-FT, réglés par la conformité du cabinet. Ils décident des
 *  cas de vigilance renforcée de tous les contrôles du cabinet. */
export function useSeuilsLcbft() {
  return useQuery({ queryKey: clesReglages.seuilsLcbft(), queryFn: lireSeuilsLcbft });
}

export function useEnregistrerSeuilsLcbft() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: enregistrerSeuilsLcbft,
    onSuccess: (donnees) => {
      qc.setQueryData(clesReglages.seuilsLcbft(), donnees);
      // Les contrôles et les vigilances d'acte déjà calculés l'étaient aux
      // anciens seuils.
      qc.invalidateQueries({ queryKey: ["lcbft"] });
      qc.invalidateQueries({ queryKey: ["operation"] });
    },
  });
}

/** Les hypothèses de calcul du bilan, réglées par cabinet.
 *
 *  PAS DE HOOK DE LECTURE ICI : elles arrivent avec le référentiel du bilan
 *  (`useReferentielBilan`), en un seul appel avec le vocabulaire. En ouvrir
 *  un second aurait fait deux sources pour le même chiffre.
 *
 *  LE CACHE DU RÉFÉRENTIEL SE REMET À JOUR À LA MAIN, et c'est le point
 *  délicat : il est posé en `staleTime: Infinity` (il ne change qu'avec un
 *  déploiement ou ce réglage-ci). Sans cette écriture, un cabinet changeait
 *  son taux de rendement et la fiche client continuait de projeter avec
 *  l'ancien jusqu'au rechargement de l'onglet. Le serveur rend exactement
 *  les deux champs à remplacer ; le vocabulaire, lui, ne bouge pas. */
export function useEnregistrerParametresBilan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: enregistrerParametresBilan,
    onSuccess: (donnees) => {
      qc.setQueryData(
        CLE_REFERENTIEL_BILAN,
        (ancien: ReferentielBilan | undefined) =>
          ancien === undefined ? ancien : { ...ancien, ...donnees },
      );
      /* Les bilans déjà calculés le sont aux anciennes hypothèses : le
         serveur les recompose (projection retraite, endettement, épargne de
         précaution), il faut les redemander. */
      qc.invalidateQueries({ queryKey: ["bilan"] });
    },
  });
}

/** Le réglage CENTRAL des hypothèses (Master seul). Après une écriture, le
 *  référentiel du bilan est redemandé : tous les cabinets qui n'ont pas posé
 *  leur propre valeur le lisent avec le nouveau réglage. */
export function useParametresBilanPlateforme() {
  return useQuery({
    queryKey: ["reglages", "parametres-bilan-plateforme"],
    queryFn: lireParametresBilanPlateforme,
  });
}

export function useEnregistrerParametresBilanPlateforme() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: enregistrerParametresBilanPlateforme,
    onSuccess: (donnees) => {
      qc.setQueryData(["reglages", "parametres-bilan-plateforme"], { ...donnees, modifiable: true });
      qc.invalidateQueries({ queryKey: CLE_REFERENTIEL_BILAN });
      qc.invalidateQueries({ queryKey: ["bilan"] });
    },
  });
}
