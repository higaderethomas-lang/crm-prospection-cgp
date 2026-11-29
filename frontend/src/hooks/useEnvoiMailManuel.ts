/**
 * Le geste d'envoi d'un mail composé à la main, commun aux modales qui
 * préremplissent un mail : rendez-vous, questionnaires, demande de pièces.
 *
 * - `envoyer` POSTe le mail depuis la boîte Gmail du CGP, verrouille le
 *   double-clic, rafraîchit le journal de la personne et rend la trace posée, ou
 *   `null` si l'envoi a échoué.
 * - Seul le 409 `boite_non_connectee` pose `refusBoite` : il rouvre le repli
 *   `mailto:` avec le chemin vers les Réglages. Toute autre panne (502 Gmail,
 *   422) se lit dans le refus d'envoi, et le geste se retente.
 * - `copier` met le mail dans le presse-papier ; un refus du navigateur
 *   s'écrit au même endroit que le refus d'envoi.
 *
 * `onRefus` laisse l'appelant écrire le refus dans son propre compte rendu
 * (la modale de rendez-vous) ; sans lui, le hook le garde dans `refusEnvoi`.
 */
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { clesCrm } from "@/hooks/useCrm";
import { ApiError } from "@/lib/api-core";
import { envoyerMail, type MailAEnvoyer, type MailEnvoye } from "@/lib/api-mails";
import { messageErreur } from "@/lib/erreurs";

export function useEnvoiMailManuel(
  personneId: string,
  options: { onRefus?: (e: unknown, defaut: string) => void } = {},
) {
  const qc = useQueryClient();
  const [envoi, setEnvoi] = useState(false);
  const [refusBoite, setRefusBoite] = useState<string | null>(null);
  const [refusEnvoi, setRefusEnvoi] = useState<string | null>(null);
  const { onRefus } = options;

  const refuser = (e: unknown, defaut: string) => {
    if (onRefus) onRefus(e, defaut);
    else setRefusEnvoi(messageErreur(e, defaut));
  };

  /** `apres` s'exécute AVANT le rafraîchissement du journal, attendu : une
   *  panne y est dite comme une panne d'envoi (le mail, lui, est parti). */
  const envoyer = async (
    mail: MailAEnvoyer,
    apres?: (trace: MailEnvoye) => Promise<void> | void,
  ): Promise<MailEnvoye | null> => {
    if (envoi) return null;
    setEnvoi(true);
    setRefusBoite(null);
    setRefusEnvoi(null);
    try {
      const trace = await envoyerMail(personneId, mail);
      await apres?.(trace);
      void qc.invalidateQueries({ queryKey: clesCrm.journal(personneId) });
      return trace;
    } catch (e) {
      if (e instanceof ApiError && e.code === "boite_non_connectee") setRefusBoite(e.message);
      else refuser(e, "L'envoi du mail a échoué.");
      return null;
    } finally {
      setEnvoi(false);
    }
  };

  /** Vrai si copié ; faux (et refus écrit) si le navigateur refuse. */
  const copier = async (sujet: string, corps: string): Promise<boolean> => {
    try {
      await navigator.clipboard.writeText(`Objet : ${sujet}\n\n${corps}`);
      return true;
    } catch {
      refuser(null, "La copie dans le presse-papier a échoué.");
      return false;
    }
  };

  const effacer = () => {
    setRefusBoite(null);
    setRefusEnvoi(null);
  };

  return { envoi, refusBoite, refusEnvoi, envoyer, copier, effacer };
}
