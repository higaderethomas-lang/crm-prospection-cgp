/**
 * Compte Yousign du cabinet : un compte par cabinet, partagé par ses conseillers,
 * réglé par le titulaire seul. Le mot de passe ne fait que passer (corps du PUT) :
 * le serveur ne le rend jamais, l'e-mail revient masqué.
 */
import { requete } from "@/lib/api-core";

export interface EspaceYousign {
  id: string;
  nom: string;
}

export interface EtatCompteYousign {
  configure: boolean;
  /** Vrai pour le titulaire du cabinet seul : lui seul écrit. */
  modifiable: boolean;
  email_masque: string | null;
  espace: EspaceYousign | null;
  etat: "connecte" | "a_reconnecter" | null;
  /** Quoi faire, en français, quand `etat` vaut `a_reconnecter`. */
  message: string | null;
  dernier_controle_le: string | null;
  consentement_le: string | null;
  consentement_par: string | null;
  /** Le cabinet dont c'est le compte (ADM-12) : un conseiller rattaché à
   *  plusieurs cabinets doit savoir lequel il règle. */
  cabinet_nom: string;
}

export interface CorpsCompteYousign {
  email: string;
  mot_de_passe: string;
  /** Requis seulement après un 409 `espace_a_choisir`. */
  workspace_id: string | null;
  consentement: boolean;
}

/** Le champ additif des réponses d'envoi en signature :
 *  l'envoi est parti en signature constatée, sans Yousign. `null` ou absent
 *  quand le compte du cabinet est connecté. */
export interface SignalSignatureElectronique {
  code: "non_configure" | "a_reconnecter";
  message: string;
  destination: "reglages_yousign";
}

export function lireCompteYousign(): Promise<EtatCompteYousign> {
  return requete<EtatCompteYousign>("/reglages/yousign");
}

export function enregistrerCompteYousign(corps: CorpsCompteYousign): Promise<EtatCompteYousign> {
  return requete<EtatCompteYousign>("/reglages/yousign", {
    method: "PUT",
    body: JSON.stringify(corps),
  });
}

export function testerCompteYousign(): Promise<EtatCompteYousign> {
  return requete<EtatCompteYousign>("/reglages/yousign/test", { method: "POST" });
}

export function supprimerCompteYousign(): Promise<void> {
  return requete<void>("/reglages/yousign", { method: "DELETE" });
}
