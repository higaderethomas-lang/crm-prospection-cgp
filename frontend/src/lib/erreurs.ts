/**
 * Traduction d'une erreur d'API en message affichable.
 *
 * Point de vérité unique, pour éviter des copies aux comportements différents :
 * un 422 détaille champ par champ, tout le reste affiche le message du
 * serveur, et une erreur qui n'est pas une ApiError rend le texte par
 * défaut fourni par l'écran.
 *
 * Vit à côté d'ApiError (api-core) : les quatre périmètres peuvent
 * l'importer sans dépendre les uns des autres.
 */
import { ApiError } from "@/lib/api-core";

/**
 * Le nom du champ dans les mots de l'écran, pas ceux du schéma.
 *
 * Un écran peut en savoir plus que cette table : il passe alors ses propres
 * intitulés à `messageErreur` (`libelles`), et ils l'emportent -
 * « ecarts.concentration_support_pct » n'a rien à faire sous un champ appelé
 * « Concentration maximale sur un support (%) ». La table sert de repli, le nom
 * technique de dernier recours.
 *
 * Le détail d'un 422 dit plus que « Corps de requête invalide. » seul ; il
 * arrive sous le nom technique du champ, que le conseiller ne voit nulle part sur
 * son écran. Ce qui n'est pas traduit ici retombe sur le nom technique : il vaut
 * mieux qu'un silence.
 */
const CHAMPS_FR: Record<string, string> = {
  montant_pu: "Montant de la prime unique",
  // Saisies de montants et de parts en pour cent.
  part_uc_pu_pct: "Part en UC de la PU",
  frais_entree_pu_pct: "Frais d'entrée PU",
  part_structures_pct: "Part en produits structurés",
  upfront_structure_pct: "Upfront du structuré",
  versement_mensuel: "Versement mensuel",
  part_uc_pp_pct: "Part en UC de la PP",
  frais_entree_pp_pct: "Frais d'entrée PP",
  montant_pp_mensuel: "Mensualité des versements programmés",
  droits_entree_pu_pct: "Droits d'entrée sur la prime unique",
  droits_entree_pp_pct: "Droits d'entrée sur les versements programmés",
  fg_uc_pct: "Frais de gestion des unités de compte",
  fg_fe_pct: "Frais de gestion du fonds en euros",
  surcommission_pct: "Taux de surcommission",
  allocation_nom: "Nom de l'allocation",
  motif_derogation: "Motif de dérogation",
  composition: "Composition",
  poids: "Poids",
  isin: "ISIN",
  nom: "Nom",
  // Le format de l'adresse est contrôlé à toute saisie manuelle, le refus
  // s'affiche donc sous un champ que le conseiller a sous les yeux.
  // « Email », le libellé du champ (un nom par chose).
  email: "Email",
  telephone: "Téléphone",
  prenom: "Prénom",
  // Refusée future au PATCH du lead, à l'import et à la création d'un
  // bénéficiaire effectif. Sans cette ligne, le tiroir du lead écrivait
  // « date_naissance : La date de naissance ne peut pas être future. » sous un
  // champ intitulé « Date de naissance ».
  date_naissance: "Date de naissance",
  // Sans elle, « capital_social doit valoir au moins 0. » s'afficherait sous la
  // fiche cabinet.
  capital_social: "Capital social",
  // Sans elles, l'écran afficherait le nom de colonne.
  coupon_verse_pct: "Coupon versé",
  url: "Lien",
};

/**
 * La phrase de Pydantic en français.
 *
 * **Le produit est en français, sans exception**, et ces messages traversaient
 * l'interface tels quels : « montant_pu : Input should be greater than or equal
 * to 0 » sous un champ « Montant (€) ». Ils viennent du framework et non de nos
 * gardes métier - ceux-là sont écrits en français côté serveur et passent
 * inchangés, faute de correspondance ici.
 *
 * Traduit par motif plutôt que mot à mot : Pydantic interpole la borne
 * (`greater than or equal to 0`, `at least 10 characters`), et une table de
 * phrases entières ne rattraperait que les bornes déjà rencontrées.
 */
/** « 1 caractère », « 10 caractères » : « au moins 1 caractères » sortait
 *  d'un modèle de mail vidé (ADM-10). */
const caracteres = (n: string) => (Number(n) > 1 ? "caractères" : "caractère");

const MOTIFS_VALIDATION: Array<[RegExp, (bornes: string[]) => string]> = [
  [/^Input should be greater than or equal to (.+)$/, ([b]) => `doit valoir au moins ${b}.`],
  [/^Input should be less than or equal to (.+)$/, ([b]) => `doit valoir au plus ${b}.`],
  [/^Input should be greater than (.+)$/, ([b]) => `doit être supérieur à ${b}.`],
  [/^Input should be less than (.+)$/, ([b]) => `doit être inférieur à ${b}.`],
  [/^String should have at least (\d+) characters?$/, ([n]) => `doit faire au moins ${n} ${caracteres(n)}.`],
  [/^String should have at most (\d+) characters?$/, ([n]) => `doit faire au plus ${n} ${caracteres(n)}.`],
  // Un texte passé par un `BeforeValidator` (`NomNonVide`) : Pydantic ne le
  // sait plus chaîne et parle d'« items ».
  [/^Value should have at most (\d+) items? after validation, not \d+$/, ([n]) => `doit faire au plus ${n} ${caracteres(n)}.`],
  [/^Input should be a valid integer, got a number with a fractional part$/, () => "doit être un nombre entier."],
  // « 33,33333 » % ou « 100000,555 » €.
  [/^Decimal input should have no more than (\d+) decimal places?$/, ([n]) => `doit avoir au plus ${n} ${Number(n) > 1 ? "décimales" : "décimale"}.`],
  [/^Field required$/, () => "est obligatoire."],
  [/^Extra inputs are not permitted$/, () => "n'est pas attendu ici."],
  [/^Input should be a valid (number|integer|decimal)$/, () => "doit être un nombre."],
  [/^Input should be a valid (date|datetime)$/, () => "doit être une date valide."],
  [/^Input should be a valid boolean.*$/, () => "doit valoir oui ou non."],
  [/^Input should be a valid (string|list|dictionary|UUID).*$/, () => "n'a pas le format attendu."],
];

/** Un détail de 422, champ et raison, dans la langue de l'interface. */
/**
 * L'intitulé d'un champ refusé, tel que le conseiller le lit à l'écran.
 *
 * LE CHEMIN INDEXÉ RETOMBE SUR SON DERNIER SEGMENT. Pydantic nomme un champ
 * de liste par son chemin complet (`{"lignes.0.montant_pu": "Input should be
 * greater than or equal to 0"}`) : sans repli, l'écran afficherait
 * « lignes.0.montant_pu doit valoir au moins 0. » alors que `montant_pu` est
 * dans la table. C'est l'index qui empêche la correspondance.
 *
 * L'ordre compte. Le chemin EXACT passe d'abord, parce qu'un appelant peut
 * vouloir nommer une position précise ; le dernier segment ne sert que de
 * repli. Sans cette précédence, les seuils d'adéquation
 * (`ecarts.concentration_support_pct`, `ecarts.concentration_emetteur_pct`)
 * se seraient tous les deux appelés « concentration ».
 */
function nomDuChamp(champ: string, libelles?: Record<string, string>): string {
  const exact = libelles?.[champ] ?? CHAMPS_FR[champ];
  if (exact) return exact;
  const dernier = champ.split(".").filter((p) => !/^\d+$/.test(p)).pop();
  if (!dernier || dernier === champ) return champ;
  return libelles?.[dernier] ?? CHAMPS_FR[dernier] ?? champ;
}

function detailFrancais(
  champ: string,
  message: string,
  libelles?: Record<string, string>,
): string {
  const nom = nomDuChamp(champ, libelles);
  // **Le garde métier du serveur est déjà français et déjà complet** : il
  // nomme lui-même ce qui cloche (« date_echeance doit être postérieure à
  // date_emission »), et le préfixer de `corps` - le nom que Pydantic donne au
  // corps entier - n'ajouterait qu'un mot que personne ne lit.
  const valeur = /^Value error, (.+)$/.exec(message);
  if (valeur) return champ === "corps" ? valeur[1] : `${nom} : ${valeur[1]}`;
  for (const [motif, rendre] of MOTIFS_VALIDATION) {
    const trouve = motif.exec(message);
    if (trouve) return `${nom} ${rendre(trouve.slice(1))}`;
  }
  return `${nom} : ${message}`;
}

/**
 * Le message que le serveur pose quand c'est PYDANTIC qui a refusé, et non un
 * garde métier (`app/erreurs.py`). Il ne dit rien : tout est dans `details`.
 */
const MESSAGE_GENERIQUE_422 = "Corps de requête invalide.";

/** Les clés de `details` qu'un garde métier pose pour le journal et le code,
 *  jamais pour l'écran : la phrase du serveur dit déjà tout (dépôts de
 *  fichier, variables de modèle inconnues). */
const INDICES_TECHNIQUES = new Set([
  "mime", "taille_octets", "inconnues",
  // La date refusée : la phrase la porte déjà, et la clé s'affichait telle
  // quelle (« (date_signature : date future) »).
  "date_signature",
]);

export function messageErreur(
  e: unknown,
  defaut: string,
  libelles?: Record<string, string>,
): string {
  if (!(e instanceof ApiError)) return defaut;
  if (e.status === 422 && e.details && Object.keys(e.details).length > 0) {
    const details = Object.entries(e.details)
      .map(([champ, message]) => detailFrancais(champ, message, libelles))
      .join(" · ");
    /* DEUX FORMES DE 422, ET LA PHRASE NE SE JETTE QUE DANS L'UNE.
     *
     * L'API met la phrase humaine dans `message` et le détail par champ dans
     * `details`. Deux familles s'y présentent :
     *
     * - **Pydantic** : `message` vaut le générique « Corps de requête
     *   invalide. », qui ne dit rien, et tout est dans `details`. C'est le cas
     *   pour lequel cette fonction a été écrite, et la phrase se jette.
     * - **Un garde métier** : `message` PORTE l'information (« Fichier trop
     *   volumineux (10 Mo maximum). ») et `details` ne porte qu'un indice
     *   technique (`{"taille_octets": "31457289"}`).
     *
     * La jeter dans le second cas laisserait le conseiller devant « taille_octets :
     * 31457289 » pour un fichier trop lourd, et « mime :
     * application/x-msdownload » pour un exécutable déposé.
     *
     * Le détail reste ajouté derrière : il nomme souvent ce qu'il faut
     * corriger (les ISIN refusés, les réponses inexploitables), ce que la
     * phrase seule ne fait pas toujours. SAUF les indices purement
     * techniques : « (mime : application/x-msdownload) » ou « (inconnues :
     * {inconnue}) » répéteraient la phrase sous un nom que le conseiller ne voit
     * nulle part. */
    if (e.message && e.message !== MESSAGE_GENERIQUE_422) {
      const utiles = Object.entries(e.details)
        .filter(([champ]) => !INDICES_TECHNIQUES.has(champ))
        .map(([champ, message]) => detailFrancais(champ, message, libelles));
      return utiles.length > 0 ? `${e.message} (${utiles.join(" · ")})` : e.message;
    }
    return details;
  }
  return e.message;
}

/** LE MOTIF D'UN REFUS D'ENREGISTREMENT, ou rien. L'indicateur d'en-tête
 *  dit déjà « Enregistrement impossible » en continu ; un bandeau qui le
 *  redit (« Erreur lors de l'enregistrement de la fiche. », « Erreur interne du
 *  serveur. », « Erreur 502 ») n'apprend rien. Seul un refus MOTIVÉ du serveur
 *  (4xx porteur d'un code métier) dit pourquoi et vaut d'être écrit ; une panne
 *  réseau ou serveur se tait ici. */
export function motifDeRefus(e: unknown): string {
  if (!(e instanceof ApiError) || e.status < 400 || e.status >= 500 || e.code === "erreur_http") return "";
  return messageErreur(e, "");
}

/** Le refus du verrou optimiste du bilan : la fiche a
 *  changé depuis qu'on l'a lue, l'enregistrement écraserait ce que le
 *  serveur sert aujourd'hui. Ce n'est pas une panne : rien n'est cassé, il
 *  faut relire avant de renvoyer.
 *
 *  Ici et non dans `pages/FicheClient` : la fiche société l'attend aussi (elle
 *  écrit la fiche du dirigeant), et un écran n'importe pas un autre écran pour un
 *  `instanceof`. */
export function estFichePerimee(erreur: unknown): boolean {
  return erreur instanceof ApiError && erreur.code === "fiche_perimee";
}


/* PAS DE `toastErreur` NI DE `useToastErreur`.
 *
 * Aucun hôte de toast n'est monté dans l'app : un `toast.error` ne rendrait
 * rien. Chaque erreur s'écrit À L'ENDROIT DU GESTE, ce qu'un helper partagé
 * ne peut pas décider à la place des écrans.
 *
 * CE QUI LES REMPLACE :
 * - `components/commun/CompteRendu` : ce qu'un geste vient de faire, posé là
 *   où il a été cliqué ;
 * - `components/commun/BandeauRefus` + `refusChargement` : ce qui n'a pas pu
 *   être chargé, en tête d'écran, dédoublonné.
 *
 * Un HOOK ne rend rien : il expose son motif (`useAtelierDocument.refus`,
 * `useEnregistrementFiche.panneDite`), et l'écran qui le monte l'écrit.
 *
 * `messageErreur`, lui seul, déplie le détail d'un 422 champ par champ. Une
 * copie locale plus pauvre rendrait « Corps de requête invalide. » là où le
 * serveur nomme le champ fautif.
 *
 * `src/test/toasts-sans-hote.test.ts` empêche la rechute. */

/** Le refus du serveur quand aucune clé Mistral n'est utilisable (409
 *  `mistral_non_configure`) : le geste d'IA se dit désactivé et renvoie
 *  vers Réglages, au lieu d'un message d'erreur. */
export function estRefusSansCle(e: unknown): boolean {
  return e instanceof ApiError && e.code === "mistral_non_configure";
}
