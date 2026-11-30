/**
 * Client API des réglages personnels : boîte Google, signature
 * et modèles de mails, seuils LCB-FT, hypothèses du bilan, clé Mistral et
 * consommation de l'IA.
 */
import { requete } from "@/lib/api";
import type { ReferentielBilan } from "@/lib/bilan-revenus";

/** Clé Mistral de l'installation : la posent l'administrateur et le
 *  titulaire d'un cabinet. Jamais la clé en clair au-delà du suffixe rendu
 *  par le serveur. */
export interface EtatCleMistral {
  etat: "aucune" | "active" | "erreur";
  suffixe: string | null;
  pose_le: string | null;
  erreur_le: string | null;
  /** Aucune clé posée ici, mais `MISTRAL_API_KEY` du serveur sert de repli :
   *  l'IA marche sans clé saisie. Optionnel : absent d'un back pas encore à
   *  jour, rien ne se dit. */
  repli_env?: boolean;
}

export function lireCleMistral(): Promise<EtatCleMistral> {
  return requete<EtatCleMistral>("/reglages/mistral");
}

export function poserCleMistral(cleApi: string): Promise<EtatCleMistral> {
  return requete<EtatCleMistral>("/reglages/mistral", {
    method: "PUT",
    body: JSON.stringify({ cle_api: cleApi }),
  });
}

export function supprimerCleMistral(): Promise<void> {
  return requete<void>("/reglages/mistral", { method: "DELETE" });
}

export function testerCleMistral(): Promise<EtatCleMistral> {
  return requete<EtatCleMistral>("/reglages/mistral/test", { method: "POST" });
}

/** Valeur en clair. Jamais mise en cache (ni TanStack Query, ni stockage) :
 *  elle ne vit que dans l'état local de la carte, le temps que l'œil est
 *  ouvert. */
export function revelerCleMistral(): Promise<{ cle_api: string }> {
  return requete<{ cle_api: string }>("/reglages/mistral/valeur");
}

/** Consommation Mistral estimée. */
export interface AgregatConsommationIA {
  appels: number;
  jetons_entree: number;
  jetons_sortie: number;
  pages: number;
  secondes_audio: number;
  cout_eur_ht: number;
}

export interface ConsommationIA {
  cabinet_id: string | null;
  /** « personnelle » : les seuls appels du lecteur, `par_conseiller` vide ;
   *  « cabinet » : l'administrateur, ou le titulaire du cabinet lu. */
  vue: "cabinet" | "personnelle";
  cabinets: { id: string; nom: string }[];
  jour: string;
  periodes: {
    aujourd_hui: AgregatConsommationIA;
    sept_jours: AgregatConsommationIA;
    mois_en_cours: AgregatConsommationIA;
    mois_precedent: AgregatConsommationIA;
  };
  par_usage: (AgregatConsommationIA & { usage: string; libelle: string })[];
  par_conseiller: (AgregatConsommationIA & {
    utilisateur_id: string | null; prenom: string | null; nom: string | null;
  })[];
  par_jour: { jour: string; appels: number; cout_eur_ht: number }[];
  jours_ecoules: number;
  jours_du_mois: number;
  projection_mois_eur_ht: number;
  plafond_journalier_eur_ht: number;
  tarifs_du: string;
}

export function lireConsommationIA(cabinetId: string | null): Promise<ConsommationIA> {
  const filtre = cabinetId ? `?cabinet_id=${encodeURIComponent(cabinetId)}` : "";
  return requete<ConsommationIA>(`/reglages/ia/consommation${filtre}`);
}

export interface StatutBoiteGoogle {
  connectee: boolean;
  adresse: string | null;
  /** Faux tant que l'installation n'a pas ses identifiants
   *  Google (.env) : le front masque le bouton Connecter. */
  configuree: boolean;
  /** Connectée et activée sont deux états distincts. Faux =
   *  boîte branchée mais aucun mail ne part. */
  envois_actifs: boolean;
  /** Le compte connecté porte-t-il Google Drive (`drive.file`) ? Nul =
   *  inconnu (non connecté, Google injoignable) : la carte ne dit alors
   *  rien. */
  drive_autorise?: boolean | null;
}

export function lireStatutBoiteGoogle(): Promise<StatutBoiteGoogle> {
  return requete<StatutBoiteGoogle>("/oauth/google/statut");
}

/** Rend l'URL d'autorisation Google ; c'est l'appelant qui y envoie le
 *  navigateur (la route est authentifiée, une redirection HTTP serait
 *  bloquée par le CORS depuis un fetch). */
export function demarrerConnexionGoogle(): Promise<{ url_autorisation: string }> {
  return requete<{ url_autorisation: string }>("/oauth/google/demarrer", {
    credentials: "include",
  });
}

export function deconnecterBoiteGoogle(): Promise<void> {
  return requete<void>("/oauth/google/", { method: "DELETE" });
}

/** Active les envois depuis la boîte du CGP. L'instant d'activation fait la
    *  frontière : les mails échus avant lui ne partiront jamais. */
export function activerEnvoisGoogle(): Promise<void> {
  return requete<void>("/oauth/google/envois", { method: "POST" });
}

/** Coupe les envois sans déconnecter la boîte. */
export function couperEnvoisGoogle(): Promise<void> {
  return requete<void>("/oauth/google/envois", { method: "DELETE" });
}

/* Signature et modèles de mails de rendez-vous.
   Les TEXTES viennent du back : l'écran de réglage les édite, la modale
   « Préparer le mail » les consomme. Aucune copie côté front. */

/** Un réseau social de la signature : le libellé s'affiche, l'URL
 *  s'ouvre. Pas d'icône, faute d'assets hébergés (côté back : ni police
 *  d'icônes ni SVG inline ne survivent à Gmail). */
interface LienSocialSignature {
  libelle: string;
  url: string;
}

/** Le bloc « trophée » de la colonne droite. Ses trois champs sont
 *  optionnels ; tous vides, la colonne et sa barre disparaissent. */
interface DistinctionSignature {
  surtitre: string;
  titre: string;
  sous_titre: string;
}

/** Les CHAMPS de la signature. Le CGP n'écrit jamais de HTML : il
 *  remplit ça, le serveur assemble et en dérive le repli texte. Seul `nom`
 *  est obligatoire. */
export interface SignatureStructuree {
  nom: string;
  titres: string[];
  photo_url: string;
  logo_url: string;
  email: string;
  telephone: string;
  adresse: string;
  site_web: string;
  liens_sociaux: LienSocialSignature[];
  distinction: DistinctionSignature | null;
  mentions_legales: string;
}

export interface SignatureMail {
  /** Signature effective en TEXTE : dérivée des champs si la signature est
   *  structurée, celle du CGP si elle est libre, la signature calculée du
      *  parcours de vente sinon. C'est elle qui part dans la partie texte du
   *  mail et dans le repli `mailto:`. */
  texte: string;
  personnalisee: boolean;
  /** Ce qui partira réellement dans la partie HTML du mail, assemblé
   *  par le serveur. L'aperçu de l'écran l'affiche TEL QUEL : il ne l'imite
   *  pas, sinon l'aperçu mentirait. */
  html: string;
  /** Les champs enregistrés, pour réalimenter le formulaire. Nul = ce CGP
   *  n'a pas de signature structurée. Les mentions légales héritées du
      *  cabinet n'y sont PAS : elles ne sont pas enregistrées. */
  structuree: SignatureStructuree | null;
  /** Les mentions légales composées de la fiche du CABINET. Elles
   *  s'appliquent d'elles-mêmes quand `structuree.mentions_legales` est
   *  vide : obligation réglementaire commune à tous les conseillers d'un
   *  cabinet, jamais à ressaisir. "" = son cabinet n'en donne aucune.
   *  OPTIONNEL et pas seulement vide : pendant une fenêtre de déploiement,
   *  le front peut être plus neuf que le back et lire une réponse qui ne
   *  porte pas encore le champ. Absent et vide se traitent pareil, aucune
   *  mention héritée (même règle que `collee`). */
  mentions_cabinet?: string;
}

/** Réponse du dépôt d'une image de signature. Seule l'URL sert
 *  ensuite : elle se repose dans le champ photo ou logo. */
export interface ImageSignatureDeposee {
  id: string;
  url: string;
  mime: string;
  taille_octets: number;
}

export interface ModeleMail {
  /** Étape du pipe ou `rappel_veille`. */
  cle: string;
  libelle: string;
  objet: string;
  corps: string;
  personnalise: boolean;
  maj_le: string | null;
}

export interface VariableModele {
  /** Avec ses accolades : « {bonjour_prenom} ». */
  cle: string;
  description: string;
}

export interface ReglagesMailsRdv {
  signature: SignatureMail;
  variables: VariableModele[];
  modeles: ModeleMail[];
}

export function lireReglagesMailsRdv(): Promise<ReglagesMailsRdv> {
  return requete<ReglagesMailsRdv>("/reglages/mails-rdv");
}

export function poserSignatureMail(signature: string): Promise<SignatureMail> {
  return requete<SignatureMail>("/reglages/mails-rdv/signature", {
    method: "PUT",
    body: JSON.stringify({ signature }),
  });
}

export function reinitialiserSignatureMail(): Promise<SignatureMail> {
  return requete<SignatureMail>("/reglages/mails-rdv/signature", {
    method: "DELETE",
  });
}

/* Signature structurée : le CGP remplit des champs, le serveur
   assemble le HTML et en dérive le repli texte. */

export function poserSignatureStructuree(
  champs: SignatureStructuree,
): Promise<SignatureMail> {
  return requete<SignatureMail>("/reglages/mails-rdv/signature-structuree", {
    method: "PUT",
    body: JSON.stringify(champs),
  });
}

export function supprimerSignatureStructuree(): Promise<SignatureMail> {
  return requete<SignatureMail>("/reglages/mails-rdv/signature-structuree", {
    method: "DELETE",
  });
}

/** Dépose une image (photo ou logo) et rend son URL publique
 *  stable, celle qui entrera dans le `<img src>` de la signature. */
export function televerserImageSignature(
  fichier: File,
): Promise<ImageSignatureDeposee> {
  const corps = new FormData();
  corps.append("fichier", fichier);
  return requete<ImageSignatureDeposee>(
    "/reglages/mails-rdv/signature/images",
    { method: "POST", body: corps },
  );
}

export function poserModeleMail(args: {
  cle: string;
  objet: string;
  corps: string;
}): Promise<ModeleMail> {
  return requete<ModeleMail>(`/reglages/mails-rdv/modeles/${args.cle}`, {
    method: "PUT",
    body: JSON.stringify({ objet: args.objet, corps: args.corps }),
  });
}

export function reinitialiserModeleMail(cle: string): Promise<ModeleMail> {
  return requete<ModeleMail>(`/reglages/mails-rdv/modeles/${cle}`, {
    method: "DELETE",
  });
}

// ─── Seuils réglables par cabinet (LCB-FT) ───
//
// Réglés PAR CABINET, contrairement au reste de ce fichier qui est personnel
// au CGP : c'est le cabinet qui répond de sa politique de conformité, pas
// chaque conseiller. Même patron que les hypothèses du bilan.

/** Un seuil tel que l'écran de réglage le liste. Le champ n'a rien à
 *  deviner : sa valeur effective, le défaut du produit (là où il revient
 *  quand on le vide) et les bornes qu'il accepte. */
interface SeuilReglable {
  /** Chemin pointé, `ecarts.concentration_support_pct`. */
  cle: string;
  libelle: string;
  valeur: number;
  defaut: number;
  min: number;
  max: number;
}

export interface SeuilsReglables {
  seuils: SeuilReglable[];
  /** Titulaire ou pilotage de la conformité du cabinet (le PUT est gardé
   *  serveur). */
  modifiable: boolean;
  /** Le cabinet réglé, nul sans rattachement. */
  cabinet_nom: string | null;
}


/** Les seuils LCB-FT du cabinet. */
export function lireSeuilsLcbft(): Promise<SeuilsReglables> {
  return requete<SeuilsReglables>("/reglages/parametres-lcbft");
}

/** N'envoie que les seuils changés ; `null` rend un seuil à son défaut. */
export function enregistrerSeuilsLcbft(
  parametres: Record<string, number | null>,
): Promise<SeuilsReglables> {
  return requete<SeuilsReglables>("/reglages/parametres-lcbft", {
    method: "PUT",
    body: JSON.stringify({ parametres }),
  });
}


/**
 * Les HYPOTHÈSES de calcul du bilan patrimonial, réglées par cabinet.
 *
 * Toutes les hypothèses de calcul sont affichées et modifiables, jamais
 * cachées dans le code. Affichées sans être modifiables, elles seraient
 * cachées derrière un déploiement.
 *
 * Seules les clés réglées partent, `null` efface la surcharge et rend
 * l'hypothèse à son défaut. Une valeur de loi de finances corrigée dans le
 * code doit continuer de rattraper les cabinets qui ne l'ont pas
 * explicitement changée.
 *
 * Le serveur rend `{parametres, hypotheses}` : la MÊME forme que les deux
 * champs correspondants du référentiel, pour que le cache de lecture se
 * remette à jour sans second appel.
 */
export function enregistrerParametresBilan(
  parametres: Record<string, Record<string, number | null>>,
): Promise<Pick<ReferentielBilan, "parametres" | "hypotheses">> {
  return requete<Pick<ReferentielBilan, "parametres" | "hypotheses">>(
    "/reglages/parametres-bilan",
    { method: "PUT", body: JSON.stringify({ parametres }) },
  );
}

/** Le réglage CENTRAL des hypothèses de calcul, Master seul : défauts +
 *  réglage de la plateforme, sans la
 *  couche d'un cabinet. Même forme que le référentiel. */
export function lireParametresBilanPlateforme(): Promise<Pick<ReferentielBilan, "parametres" | "hypotheses"> & { modifiable: boolean }> {
  return requete("/reglages/parametres-bilan-plateforme");
}

/** Le corps porte aussi le barème de l'impôt (`revenus.bareme_ir_1_part`,
 *  liste de tranches) et son année (`revenus.bareme_ir_annee`), réglés ici seulement. */
export function enregistrerParametresBilanPlateforme(
  parametres: Record<string, Record<string, unknown>>,
): Promise<Pick<ReferentielBilan, "parametres" | "hypotheses">> {
  return requete<Pick<ReferentielBilan, "parametres" | "hypotheses">>(
    "/reglages/parametres-bilan-plateforme",
    { method: "PUT", body: JSON.stringify({ parametres }) },
  );
}

/* Les textes juridiques des documents : le DÉFAUT du gabarit et la
   surcharge du cabinet. L'effectif se dérive (surcharge sinon défaut) ;
   `modifiable` dit si l'utilisateur pilote la conformité (le PUT est gardé
   serveur). */


