/**
 * Mail de confirmation de rendez-vous : rendu du mail prérempli proposé à
 * la planification, au report et à l'avancée d'étape d'un RDV.
 *
 * CE MODULE NE PORTE PAS DE TEXTE. Les
 * modèles vivent au back et arrivent par `GET /reglages/mails-rdv` :
 * celui que le CGP a réécrit, sinon le texte par défaut du PROCESS DE
 * VENTE. Une copie côté front obligerait à reporter à la main toute
 * retouche du back.
 *
 * Ce qui reste ici : la SUBSTITUTION, alignée mot pour mot sur
 * `rendre()` de `backend/app/services/mails_rdv.py`, pour que le client
 * lise le même mail que le message parte de la modale ou de la file
 * automatique.
 */
import { dateLongue, heureCourte } from "@/lib/formats";
import { nomComplet, prenomAffiche } from "@/lib/noms";

/** Ancre d'insertion du lien de dépôt : marqueur posé dans les
 *  modèles qui réclament des pièces, remplacé au rendu par l'URL, ou effacé
 *  avec sa ligne quand aucun lien n'existe. */
const ANCRE_LIEN_DEPOT = "{lien_depot}";

/** Ancre du lien de visioconférence : posée dans le
 *  corps quand le conseiller coche la case Meet, remplacée par l'URL du
 *  Meet au moment de l'envoi (le lien n'existe pas avant : c'est le serveur
 *  qui crée l'événement). Elle n'est PAS une variable de modèle :
 *  la file automatique ne crée aucun événement, un modèle qui la porterait
 *  enverrait « {lien_visio} » en clair chez le client. */
const ANCRE_LIEN_VISIO = "{lien_visio}";

/** Phrase qui porte l'ancre quand la visio est choisie. Visible et éditable
 *  dans l'aperçu : le conseiller la déplace ou la réécrit. */
const PHRASE_VISIO = "Lien de la visioconférence : ";

/** Ancre de l'adresse du rendez-vous en présentiel (par exemple au
 *  domicile de la personne).
 *  PRÉSENTIEL OU VISIO, JAMAIS LES DEUX : le corps porte l'une ou l'autre.
 *  Comme `{lien_visio}`, ce n'est PAS une variable de modèle : la
 *  file automatique ne sait pas où se tient le rendez-vous, elle enverrait
 *  « {adresse} » en clair chez le client. */
const ANCRE_ADRESSE = "{adresse}";

const PHRASE_ADRESSE = "Adresse du rendez-vous : ";

/** Modèle effectif servi par le back : `objet` est la partie
 *  spécifique du sujet, `corps` porte les variables `{bonjour_prenom}`,
 *  `{date}`, `{lien_depot}` et `{signature}`. */
export interface ModeleMailRdv {
  objet: string;
  corps: string;
}

/** Le mail de ce modèle réclame-t-il un lien de dépôt ? Dérivé du corps
 *  EFFECTIF, donc juste même quand le CGP a ajouté (ou retiré) l'ancre de
 *  son côté : préparer un mail sans ancre ne crée aucun lien. */
export function modeleAvecLienDepot(modele: ModeleMailRdv): boolean {
  return modele.corps.includes(ANCRE_LIEN_DEPOT);
}

export interface MailRdv {
  destinataire: string;
  sujet: string;
  corps: string;
}

/** Retire la ligne de l'ancre non remplacée et la ligne vide qui la suit :
 *  sans lien, le corps se referme sans trou. Même algorithme que
 *  `_retirer_ligne_lien` du back, sur les lignes et pas par expression
 *  régulière : le texte autour de l'ancre est celui du CGP, il peut ne pas
 *  se terminer par une ligne vide. */
function retirerLigneAncre(corps: string, ancre: string): string {
  const gardees: string[] = [];
  let retirerVide = false;
  for (const ligne of corps.split("\n")) {
    if (ligne.includes(ancre)) {
      retirerVide = true;
      continue;
    }
    if (retirerVide && ligne === "") {
      retirerVide = false;
      continue;
    }
    retirerVide = false;
    gardees.push(ligne);
  }
  return gardees.join("\n");
}

export function construireMailRdv(args: {
  email: string;
  prenom: string | null;
  nom: string;
  /** Date du RDV au format ISO (YYYY-MM-DD). */
  dateRdv: string;
  /** Heure optionnelle, "HH:MM" : ajoutée à la date dans le mail. */
  heureRdv?: string | null;
  /** Modèle effectif de l'étape, servi par le back. */
  modele: ModeleMailRdv;
  /** URL complète du portail de dépôt, insérée à l'ancre du corps.
   *  Nulle ou absente (génération en échec, modèle sans ancre) : la ligne
   *  de l'ancre disparaît. */
  lienDepot?: string | null;
  /** CGP connecté (/moi) : son nom compose l'objet du mail avec celui du
   *  client. Il n'est pas personnalisable, contrairement à la signature. */
  cgp: { prenom: string; nom: string };
  /** Signature effective du CGP, servie par le back : la sienne si elle est
   *  libre, la signature calculée du PROCESS DE VENTE sinon. */
  signature: string;
}): MailRdv {
  const date =
    dateLongue(args.dateRdv) +
    (args.heureRdv ? ` à ${heureCourte(args.heureRdv)}` : "");
  const bonjour = args.prenom ? `Bonjour ${prenomAffiche(args.prenom)},` : "Bonjour,";
  // .replace(/re/g, ...) et non .replaceAll : la cible tsc du front est
  // ES2020 (tsconfig.app.json), replaceAll n'y existe pas.
  let corps = args.modele.corps
    .replace(/\{bonjour_prenom\}/g, bonjour)
    // `{salutation}` est l'ANCIEN nom de la même variable :
    // toujours substitué, jamais proposé. Un modèle enregistré avant le
    // renommage le porte encore, et l'oublier enverrait « {salutation} »
    // en clair chez le client. Même règle qu'au back (`rendre`).
    .replace(/\{salutation\}/g, bonjour)
    .replace(/\{date\}/g, date);
  // `{signature}` N'EST PAS substituée ici : le
  // CGP relit et corrige SA phrase, pas quinze lignes de mentions légales.
  // C'est le serveur qui la pose à l'envoi (`services/emails.py`), donc une
  // signature corrigée aux Réglages part même dans un mail déjà préparé.
  if (corps.includes(ANCRE_LIEN_DEPOT)) {
    corps = args.lienDepot
      ? corps.replace(/\{lien_depot\}/g, args.lienDepot)
      : retirerLigneAncre(corps, ANCRE_LIEN_DEPOT);
  }
  // Objet « {client} et {CGP} - {objet} » : un nom manquant s'omet avec son
  // « et », les deux manquants laissent l'objet seul (`sujet_mail` du back).
  const noms = [
    nomComplet(args.prenom, args.nom),
    nomComplet(args.cgp.prenom, args.cgp.nom),
  ]
    .filter(Boolean)
    .join(" et ");
  return {
    destinataire: args.email,
    sujet: noms ? `${noms} - ${args.modele.objet}` : args.modele.objet,
    corps,
  };
}

/** Le corps prêt pour un canal SANS serveur : la variable y est remplacée
 *  localement, faute de quoi le client lirait « {signature} » en clair.
 *  L'ancre de visio, elle, ne peut pas être remplacée hors serveur (le Meet
 *  n'existe pas encore) : sa ligne disparaît. L'adresse, si, elle est
 *  connue ici : elle est substituée, sinon sa ligne disparaît aussi. */
export function corpsAvecSignature(
  corps: string,
  signature: string,
  adresse?: string | null,
): string {
  const avecSignature = retirerLigneVisio(
    corps.replace(/\{signature\}/g, signature),
  );
  return adresse
    ? avecSignature.replace(ANCRE_ADRESSE, adresse)
    : retirerLigneAdresse(avecSignature);
}

/** Le corps avec une ligne d'ancre insérée avant la signature (ou en pied à
 *  défaut) : le lien ne se lit pas sous les mentions légales. Sans effet si
 *  l'ancre y est déjà : le conseiller qui l'a déplacée la garde où il l'a
 *  mise. */
function insererLigneAncre(corps: string, phrase: string, ancre: string): string {
  if (corps.includes(ancre)) return corps;
  const ligne = `${phrase}${ancre}`;
  const position = corps.indexOf("{signature}");
  if (position === -1) return `${corps.trimEnd()}\n\n${ligne}`;
  return (
    `${corps.slice(0, position).trimEnd()}\n\n${ligne}\n\n` +
    corps.slice(position)
  );
}

/** Le corps avec la ligne de l'ancre de visio. */
export function insererAncreVisio(corps: string): string {
  return insererLigneAncre(corps, PHRASE_VISIO, ANCRE_LIEN_VISIO);
}

/** Le corps sans la ligne de l'ancre de visio (lieu changé, repli
 *  mailto:). Même mécanique que la ligne du lien de dépôt. */
export function retirerLigneVisio(corps: string): string {
  return corps.includes(ANCRE_LIEN_VISIO)
    ? retirerLigneAncre(corps, ANCRE_LIEN_VISIO)
    : corps;
}

/** Le corps avec la ligne de l'ancre d'adresse (rendez-vous en
 *  présentiel). L'adresse elle-même est substituée par le serveur à
 *  l'envoi, comme le lien du Meet : le conseiller la corrige jusqu'au
 *  dernier moment sans que le mail se réécrive sous ses doigts. */
export function insererAncreAdresse(corps: string): string {
  return insererLigneAncre(corps, PHRASE_ADRESSE, ANCRE_ADRESSE);
}

/** Le corps sans la ligne de l'ancre d'adresse (passage en visio, repli
 *  mailto:). */
export function retirerLigneAdresse(corps: string): string {
  return corps.includes(ANCRE_ADRESSE)
    ? retirerLigneAncre(corps, ANCRE_ADRESSE)
    : corps;
}

/** Lien mailto: du mail (ouvre le client mail du poste, aucun envoi serveur).
 *  Sauts de ligne du corps en CRLF : RFC 6068 attend %0D%0A, un client
 *  strict collerait les lignes d'un %0A nu. */
export function lienMailto(mail: MailRdv): string {
  return (
    `mailto:${encodeURIComponent(mail.destinataire)}` +
    `?subject=${encodeURIComponent(mail.sujet)}` +
    `&body=${encodeURIComponent(mail.corps.replace(/\n/g, "\r\n"))}`
  );
}
