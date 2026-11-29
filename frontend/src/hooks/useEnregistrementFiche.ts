/**
 * L'ENREGISTREMENT AUTOMATIQUE D'UNE FICHE PATRIMONIALE (cadence et verrou
 * optimiste).
 *
 * Les informations s'enregistrent seules, sans bouton « Enregistrer ». La
 * mécanique vivait dans `pages/FicheSociete` ; elle en est sortie parce que cet
 * écran en tient maintenant DEUX : la fiche de la société, et celle du
 * DIRIGEANT, où les exercices se saisissent désormais. Deux personnes, deux
 * documents, deux verrous - et un seul mécanisme, monté deux fois, plutôt
 * qu'un second écrit à la main qui aurait divergé au premier correctif.
 *
 * LES QUATRE PIÈGES, tous rencontrés en vrai, tous tenus ici :
 *
 * - la VERSION se remet à jour depuis la réponse du PUT. L'oublier fait
 *   refuser le deuxième envoi par le verrou, et l'écran s'arrête
 *   d'enregistrer sans que personne le voie ;
 * - un INSTANTANÉ de ce qui est parti évite de réécrire à l'identique en
 *   boucle. C'est lui aussi qui ARME : tant qu'il est nul, la fiche n'est
 *   pas lue et rien ne part - ouvrir une fiche ne doit jamais l'enregistrer,
 *   et quitter avant sa lecture ne doit pas emporter une fiche vierge ;
 * - la fermeture de l'onglet emporte le dernier envoi (`keepalive`), sinon
 *   les deux dernières secondes de saisie sont perdues ;
 * - un REFUS DE VERSION ne se rejoue pas. Le serveur a protégé le document
 *   d'un autre écran : renvoyer le même corps referait refuser, en boucle et
 *   en silence. L'envoi s'arrête, `conflit` passe à vrai, ET UN SIGNAL SORT :
 *   un écran qui n'affiche pas ce conflit-là (celui de la fiche société
 *   n'était lu nulle part) laissait sinon jeter en silence tout
 *   ce qui se tapait ensuite. Le toast est le plancher, le bandeau est le
 *   confort.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import {
  enregistrerFichePatrimoniale, versionDeLaFiche,
  type VersionFichePatrimoniale,
} from "@/lib/api";
import type { FichePatrimoniale } from "@/lib/api-types";
import { estFichePerimee, motifDeRefus } from "@/lib/erreurs";

/* Même cadence que la fiche client : deux secondes après la dernière
   frappe. Assez court pour qu'un onglet fermé ne perde rien, assez long
   pour ne pas écrire à chaque caractère. */
const DELAI_SAUVEGARDE_MS = 2000;
/* Une panne qui DURE se re-signale, au plus une fois par minute : ni un
   toast par tentative, ni un silence de dix minutes. */
const INTERVALLE_RESIGNAL_MS = 60000;

export type EnregistrementFiche = {
  /** Un envoi est en vol. */
  enCours: boolean;
  /** L'heure du dernier envoi accepté, nulle tant qu'il n'y en a pas eu. */
  enregistreLe: Date | null;
  /** Le serveur a refusé : la fiche a changé de son côté depuis la lecture.
   *  Plus rien ne part tant qu'on n'a pas ré-armé sur une version fraîche. */
  conflit: boolean;
  /** Le dernier envoi a échoué pour autre chose (réseau, 500). Il repartira
   *  à la prochaine frappe ; l'entête doit cesser de dire « Enregistré ». */
  enPanne: boolean;
  /** LE MOTIF DE LA PANNE, à écrire par l'écran. Ce hook le
   *  posait lui-même en `toast.error`, qui est muet : la saisie
   *  continuait de se remplir alors que plus rien ne partait au serveur. Un
   *  hook ne rend rien - il expose, la fiche affiche. Nul tant qu'aucune
   *  panne n'a été signalée. */
  panneDite: string | null;
  /** ARME l'enregistrement sur ce qui vient d'être LU : la version du
   *  document et le corps exact qu'il porte. Rien n'est envoyé. À rappeler
   *  après un rechargement, c'est lui qui lève le conflit. */
  armer: (corps: Record<string, unknown>, version: VersionFichePatrimoniale) => void;
};

/**
 * @param personneId  la personne dont on écrit la fiche (nulle = rien à faire).
 * @param corps       ce qui partirait maintenant, corps entier du `PUT`
 *                    (il remplace le document). Nul = pas encore prêt.
 * @param options     `miroirsIdentite: false` quand l'écran qui enregistre ne
 *                    montre pas l'identité de cette personne.
 */
export function useEnregistrementFiche(
  personneId: string | null | undefined,
  corps: Record<string, unknown> | null,
  options: {
    miroirsIdentite?: boolean;
    /** La réponse du PUT : la lecture en cache d'un autre écran s'y remet à
     *  jour, sinon il rouvrirait une version périmée. */
    surEnregistre?: (reponse: FichePatrimoniale) => void;
  } = {},
): EnregistrementFiche {
  const [enCours, setEnCours] = useState(false);
  const [enregistreLe, setEnregistreLe] = useState<Date | null>(null);
  const [conflit, setConflit] = useState(false);
  const [enPanne, setEnPanne] = useState(false);
  const miroirsIdentite = options.miroirsIdentite;
  const surEnregistre = useRef(options.surEnregistre);
  surEnregistre.current = options.surEnregistre;
  const verrou = useRef<VersionFichePatrimoniale>({
    updated_at: null, bilan_personne_id: null,
  });
  const derniereEnregistree = useRef<string | null>(null);
  const minuterie = useRef<ReturnType<typeof setTimeout> | null>(null);
  const envoiEnCours = useRef(false);
  const derniereErreurLe = useRef(0);
  /* Le conflit est lu dans une clôture posée il y a deux secondes : l'état
     de rendu y serait périmé, la ref ne l'est jamais. */
  const conflitRef = useRef(false);
  const sauvegarderRef = useRef<(options?: { keepalive?: boolean }) => void>(() => {});

  const armer = useCallback(
    (corpsLu: Record<string, unknown>, version: VersionFichePatrimoniale) => {
      verrou.current = version;
      derniereEnregistree.current = JSON.stringify(corpsLu);
      conflitRef.current = false;
      setConflit(false);
      setEnPanne(false);
    },
    [],
  );

  /** Un signal qui se répète tant que la panne dure, au plus une fois par
   *  minute. Un enregistrement automatique qui échoue en silence est pire
   *  qu'un bouton : le conseiller croit son travail à l'abri. */
  /* CE QUE LE HOOK NE PEUT PAS AFFICHER. Le signal partait en
     `toast.error`, qui est muet : un enregistrement automatique
     qui échoue en silence est pire qu'un bouton, le conseiller croit son
     travail à l'abri. Un hook ne rend rien - il expose le motif, et la fiche
     qui le monte l'écrit en tête. Le limiteur reste : il évite un rendu par
     réessai de dix secondes. */
  const [panneDite, setPanneDite] = useState<string | null>(null);
  const signalerUneFoisParMinute = useCallback((message: string) => {
    if (Date.now() - derniereErreurLe.current <= INTERVALLE_RESIGNAL_MS) return;
    derniereErreurLe.current = Date.now();
    setPanneDite(message);
  }, []);

  const sauvegarder = useCallback(
    async (envoi: { keepalive?: boolean } = {}) => {
      if (!personneId || !corps || envoiEnCours.current) return;
      // Rien n'est parti tant que rien n'est lu : voir « l'instantané arme »
      // en tête de module.
      if (derniereEnregistree.current === null) return;
      if (conflitRef.current) return;
      const instantane = JSON.stringify(corps);
      // Rien n'a bougé depuis le dernier envoi : ne pas réécrire à
      // l'identique, chaque PUT change `updated_at` et invalide les autres
      // onglets pour rien.
      if (instantane === derniereEnregistree.current) return;
      envoiEnCours.current = true;
      setEnCours(true);
      try {
        const reponse = await enregistrerFichePatrimoniale(personneId, corps, {
          version: verrou.current,
          keepalive: envoi.keepalive,
          miroirsIdentite,
        });
        verrou.current = versionDeLaFiche(reponse);
        derniereEnregistree.current = instantane;
        surEnregistre.current?.(reponse);
        setEnregistreLe(new Date());
        setEnPanne(false);
      } catch (e) {
        if (estFichePerimee(e)) {
          conflitRef.current = true;
          setConflit(true);
          // ET ON LE DIT. Un conflit qu'aucun écran n'affiche est une saisie
          // jetée en silence : la garantie minimale est le toast, au plus un
          // par minute comme toute panne qui dure.
          signalerUneFoisParMinute(
            "Cette fiche a changé de son côté depuis son chargement : plus "
            + "rien ne s'enregistre. Rechargez pour repartir de la version "
            + "enregistrée, votre saisie est conservée à l'écran.",
          );
          return;
        }
        setEnPanne(true);
        /* L'indicateur de l'en-tête dit déjà
           « Enregistrement en échec » ; le bandeau ne parle que d'un refus motivé. */
        const motif = motifDeRefus(e);
        if (motif) signalerUneFoisParMinute(motif);
      } finally {
        envoiEnCours.current = false;
        setEnCours(false);
      }
    },
    [corps, miroirsIdentite, personneId, signalerUneFoisParMinute],
  );

  // La ref porte la dernière version de la fonction : la minuterie posée il
  // y a deux secondes appellerait sinon une clôture périmée, avec les
  // données d'avant la dernière frappe.
  useEffect(() => {
    sauvegarderRef.current = (options) => void sauvegarder(options);
  }, [sauvegarder]);

  /* Toute frappe arme la minuterie. Elle ne part qu'après le chargement :
     `derniereEnregistree` reste nul tant que la fiche n'est pas lue, et
     l'instantané initial la remplit sans rien envoyer. */
  useEffect(() => {
    if (derniereEnregistree.current === null) return;
    if (minuterie.current) clearTimeout(minuterie.current);
    minuterie.current = setTimeout(
      () => sauvegarderRef.current(), DELAI_SAUVEGARDE_MS,
    );
    return () => {
      if (minuterie.current) clearTimeout(minuterie.current);
    };
  }, [corps]);

  /* Quitter la page emporte ce qui n'est pas encore parti. Sans cela, les
     deux dernières secondes de saisie disparaissent - et ce sont souvent
     celles qu'on vient de taper avant de fermer.

     PAR LA REF, ET POSÉ UNE FOIS. Un effet qui dépendrait de
     `sauvegarder` (elle change à chaque frappe) rejouerait son nettoyage,
     donc une clôture PÉRIMÉE, à chaque changement du corps : à l'ouverture,
     la première portait la fiche vierge d'avant chargement et partait en
     `keepalive` dès que la fiche lue arrivait. Une fiche ouverte puis
     refermée sans une frappe revenait VIDE. */
  useEffect(() => {
    const partirAvecLaPage = () => sauvegarderRef.current({ keepalive: true });
    window.addEventListener("pagehide", partirAvecLaPage);
    return () => {
      window.removeEventListener("pagehide", partirAvecLaPage);
      partirAvecLaPage();
    };
  }, []);

  return { enCours, enregistreLe, conflit, enPanne, armer, panneDite };
}
