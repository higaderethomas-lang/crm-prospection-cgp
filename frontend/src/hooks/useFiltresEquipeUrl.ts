/**
 * Le PERIMETRE d'equipe (reseau, cabinet, conseiller) porte par l'adresse.
 *
 * POURQUOI L'ADRESSE ET PAS UN `useState`. Un ecran qui garderait son
 * perimetre en etat local le verrait remis a « Tous » au rechargement,
 * **sans que rien ne change a l'ecran**. Le conseiller relirait la meme page
 * en croyant regarder le meme perimetre, alors qu'il regarderait le reseau
 * entier.
 *
 * L'ONGLET DE `/crm` VIT DEJA DANS L'ADRESSE (`?tab=pipe`) : c'est la
 * meme regle, pour la donnee qui decide de ce que la page COMPTE. Un
 * perimetre dans l'adresse se recharge, se met en signet, et se colle dans une
 * conversation.
 *
 * UNE SEULE DEFINITION POUR TOUS LES ECRANS QUI FILTRENT PAR EQUIPE : des
 * copies d'une regle de navigation divergent au premier ajustement.
 *
 * « TOUS » NE S'ECRIT PAS DANS L'ADRESSE : c'est la valeur par defaut, et une
 * adresse propre est celle qu'on ose coller. `?reseau=all&cabinet=all` serait
 * du bruit, et surtout ferait croire a un filtre pose.
 */
import { useCallback, useEffect, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

import type { FiltresEquipe } from "@/lib/api-types";

/** Le nom de chaque filtre dans l'adresse. Court, lisible dans une barre
 *  d'adresse, et sans prefixe : l'ecran donne deja le contexte. */
const CLES = { reseau: "reseau", cabinet: "cabinet", conseiller: "conseiller" } as const;

export interface FiltresEquipeUrl {
  reseauId: string;
  cabinetId: string;
  conseillerId: string;
  setReseauId: (v: string) => void;
  setCabinetId: (v: string) => void;
  setConseillerId: (v: string) => void;
  /** Les trois d'un coup, en UNE navigation : trois appels
   *  successifs partent chacun de l'adresse du rendu courant et le dernier
   *  efface les deux autres. Une clé absente n'est pas touchée. */
  setPerimetre: (v: { reseau?: string; cabinet?: string; conseiller?: string }) => void;
  /** Le corps de requete, `undefined` par filtre non pose. */
  filtres: FiltresEquipe;
  /** Faux tant qu'un identifiant de l'adresse attend les référentiels : les
   *  requêtes qui portent `filtres` l'attendent (`enabled`). Leur chargement
   *  se lit alors sur `isPending`, jamais sur `isLoading` : une requête qui
   *  attend n'est pas « en chargement » pour TanStack Query, et l'écran
   *  montrerait son état vide et des tuiles à 0. */
  pret: boolean;
}

/** Ce que la page sait du périmètre de l'appelant : la requête des
 *  référentiels d'équipe (`["referentiels-equipe"]`), telle quelle. */
export interface ReferentielsPerimetre {
  data?: { reseaux: { id: string }[]; cabinets: { id: string }[] };
  isError?: boolean;
}

/* UN RÉSEAU OU UN CABINET HORS DU PÉRIMÈTRE NE PART JAMAIS AU SERVEUR.
 * Le lien `?reseau=` d'un autre réseau, ouvert par un utilisateur sans barre
 * de filtres (ses seuls clients), ou par un responsable qui n'a pas de
 * sélecteur de réseau, viderait l'écran ; le serveur le refuse (404), ce
 * serait un écran d'erreur. La règle est celle de la barre, posée ici pour tous : un
 * identifiant absent des référentiels sort de l'adresse. Et AVANT TOUTE
 * REQUÊTE : tant que les référentiels ne sont pas arrivés, `pret` est faux et
 * les requêtes attendent. Partir sans le paramètre, ce serait
 * lire tout le groupe pour un Master, export compris, puis relire filtré.
 * Référentiels en échec : il passe tel quel, le serveur garde la règle. */
function admis(
  id: string,
  liste: { id: string }[] | undefined,
  referentiels: ReferentielsPerimetre | undefined,
): string | undefined {
  if (id === "all") return undefined;
  if (!referentiels || referentiels.isError) return id;
  if (!liste) return undefined;
  return liste.some((x) => x.id === id) ? id : undefined;
}

export function useFiltresEquipeUrl(referentiels?: ReferentielsPerimetre): FiltresEquipeUrl {
  const [params, setParams] = useSearchParams();

  const reseauId = params.get(CLES.reseau) ?? "all";
  const cabinetId = params.get(CLES.cabinet) ?? "all";
  const conseillerId = params.get(CLES.conseiller) ?? "all";
  const reseauAdmis = admis(reseauId, referentiels?.data?.reseaux, referentiels);
  const cabinetAdmis = admis(cabinetId, referentiels?.data?.cabinets, referentiels);

  /* La FUSION est le point delicat : `setSearchParams({ tab })` remplace la
     chaine ENTIERE, ce qui effacerait les filtres au premier clic d'onglet.
     On repart donc toujours des parametres courants. `replace` pour que le
     bouton Retour du navigateur ne remonte pas un cran par filtre pose. */
  const poser = useCallback(
    (cle: string, valeur: string) => {
      setParams(
        (courants) => {
          const suivants = new URLSearchParams(courants);
          if (valeur === "all") suivants.delete(cle);
          else suivants.set(cle, valeur);
          return suivants;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const charges = referentiels?.data !== undefined;
  const enAttente =
    !!referentiels && !referentiels.isError && !charges
    && (reseauId !== "all" || cabinetId !== "all");
  const reseauEtranger = charges && reseauId !== "all" && reseauAdmis === undefined;
  const cabinetEtranger = charges && cabinetId !== "all" && cabinetAdmis === undefined;
  useEffect(() => {
    if (reseauEtranger) poser(CLES.reseau, "all");
  }, [reseauEtranger, poser]);
  useEffect(() => {
    if (cabinetEtranger) poser(CLES.cabinet, "all");
  }, [cabinetEtranger, poser]);

  const setReseauId = useCallback((v: string) => poser(CLES.reseau, v), [poser]);
  const setCabinetId = useCallback((v: string) => poser(CLES.cabinet, v), [poser]);
  const setConseillerId = useCallback((v: string) => poser(CLES.conseiller, v), [poser]);
  const setPerimetre = useCallback(
    (v: { reseau?: string; cabinet?: string; conseiller?: string }) => {
      setParams(
        (courants) => {
          const suivants = new URLSearchParams(courants);
          for (const [cle, valeur] of Object.entries(v)) {
            if (valeur === undefined) continue;
            if (valeur === "all") suivants.delete(CLES[cle as keyof typeof CLES]);
            else suivants.set(CLES[cle as keyof typeof CLES], valeur);
          }
          return suivants;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const filtres = useMemo<FiltresEquipe>(
    () => ({
      conseiller_id: conseillerId === "all" ? undefined : conseillerId,
      cabinet_id: cabinetAdmis,
      reseau_id: reseauAdmis,
    }),
    [conseillerId, cabinetAdmis, reseauAdmis],
  );

  return {
    reseauId, cabinetId, conseillerId,
    setReseauId, setCabinetId, setConseillerId, setPerimetre,
    filtres,
    pret: !enAttente,
  };
}
