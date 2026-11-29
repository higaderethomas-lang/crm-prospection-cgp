/**
 * LE DÉTENTEUR PAR DÉFAUT, sans pré-cocher « Commun » partout. Logique, toujours
 * modifiable : ce module propose et filtre, il ne réécrit jamais une saisie.
 *
 * 1. Fiche d'une personne ouverte : ce qui est ajouté lui appartient ; vue du
 *    foyer : le commun.
 * 2. Supports individuels par nature (livrets, PEL, PEA, compte-titres, PER) :
 *    le commun n'est pas proposé (seuls le compte courant, l'assurance-vie,
 *    le contrat de capitalisation et « Autre » l'admettent).
 * 3. Résidence principale d'un couple marié en communauté : commun par défaut.
 * 4. Revenus : le commun (« Commun ») seulement pour les revenus fonciers et de
 *    capitaux ; salaires et pensions toujours individuels.
 *
 * Générique sur la clé : attribution du patrimoine (`personne:<id>`, `Commun`)
 * ou titulaire de revenu (`personne1`, `foyer`). Un enfant sera
 * une personne de la liste de plus quand le modèle l'acceptera ; aujourd'hui
 * l'attribution ne sait nommer que les membres du foyer.
 */
import { blocDuPlacement, type BlocPlacement } from "@/lib/bilan-patrimoine";

export type NatureDetenue =
  | { famille: "placement"; type: string; bloc?: BlocPlacement }
  | { famille: "bien"; type: string }
  | { famille: "revenu"; categorie: string }
  /** AGA, BSPCE : attribués nommément à un salarié ou un dirigeant */
  | { famille: "titre" };

export type ContexteDetenteur<C extends string> = {
  /** Les personnes, dans l'ordre du foyer : le référent en tête. */
  personnes: readonly C[];
  /** La clé du commun : « Commun » au patrimoine, « foyer » aux revenus. */
  commun: C;
  /** La personne dont la fiche est ouverte ; `null` sur la vue du foyer. */
  personneOuverte: C | null;
  coupleEnCommunaute: boolean;
};

/* LA SEULE TABLE DES TYPES QUI ADMETTENT LE COMMUN, par bloc :
   - disponibilités : le compte courant et « Autre » ; livrets, PEL, CEL,
     compte à terme sont individuels (un PEL ne peut pas être commun) ;
   - supports financiers : l'assurance-vie, le contrat de capitalisation et
     « Autre » (co-adhésion) ; PEA, compte-titres et le reste sont individuels ;
   - épargne retraite : rien (PER et ses ancêtres) ;
   - placements alternatifs : `null`, pas de règle.
   Un type hors liste (saisie d'avant) est individuel. Comparaison sans casse
   ni trait d'union (« Assurance vie » d'avant = « Assurance-vie »). */
const TYPES_COMMUNS_PAR_BLOC: Record<BlocPlacement, readonly string[] | null> = {
  disponibilites: ["Compte courant", "Compte de dépôt / courant", "Autre"],
  investie: ["Assurance-vie", "Contrat de capitalisation", "Autre"],
  retraite: [],
  alternatifs: null,
};

const cleDeType = (type: string) => type.trim().toLowerCase().replace(/-/g, " ");

/** Un support qui n'a qu'un titulaire.
 *  Une ligne sans type n'est encore rien (hors épargne retraite, individuelle
 *  quel que soit le type) : le type choisi tranche ensuite. */
export function supportIndividuel(placement: { type?: string; bloc?: BlocPlacement }): boolean {
  const bloc = blocDuPlacement(placement);
  if (bloc === "retraite") return true;
  const type = cleDeType(placement.type ?? "");
  const communs = TYPES_COMMUNS_PAR_BLOC[bloc];
  if (communs === null || type === "") return false;
  return !communs.some((permis) => cleDeType(permis) === type);
}

/** Les seuls revenus que le commun peut détenir (fonciers, et
 *  revenus de capitaux : dividendes et intérêts). */
const CATEGORIES_REVENU_DU_FOYER = new Set(["fonciers", "rcm_dividendes", "rcm_interets"]);

/** Le commun est-il un détenteur possible de cette nature ? */
export function communPermis(nature: NatureDetenue): boolean {
  if (nature.famille === "placement") return !supportIndividuel(nature);
  if (nature.famille === "revenu") return CATEGORIES_REVENU_DU_FOYER.has(nature.categorie);
  if (nature.famille === "titre") return false;
  return true;
}

/** Marié, sous un régime de communauté. Un mariage sans régime
 *  saisi est sous le régime légal, la communauté réduite aux acquêts. */
export function enCommunaute(situation: string, regime: string): boolean {
  if (situation !== "Marié(e)" && situation !== "Remarié(e)") return false;
  return regime.trim() === "" || regime.startsWith("Communauté");
}

/** Le nom d'un support individuel resté en commun (saisi avant, jamais
 *  réécrit) : un seul libellé en Fiscalité et en Objectifs. */
export const COMMUN_A_ATTRIBUER = "Commun (à attribuer)";
/** Le nom d'une attribution que rien ne tranche (héritage ambigu, membre parti). */
export const NON_ATTRIBUE = "Non attribué";

/* Un contrat au nom d'un enfant (assurance-vie
   d'un mineur). L'attribution `enfant:<id>` ancre sur l'identifiant stable de
   l'enfant (`Enfant.id`, posé à sa création ou au premier choix), jamais sur
   son rang : retirer ou réordonner un enfant ne passe pas son contrat à un
   autre. Un contrat d'enfant compte au patrimoine du foyer, ne se lit jamais
   comme Monsieur ou Madame (le serveur le lit « foyer »,
   `bilan_revenus.titulaire_depuis_attribution`) et se range, dans une
   répartition par personne, dans un groupe « Enfants ». */
export const PREFIXE_ENFANT = "enfant:";
export type AttributionEnfant = `enfant:${string}`;
export const LIBELLE_ENFANTS = "Enfants";

export function cleEnfant(id: string): AttributionEnfant {
  return `${PREFIXE_ENFANT}${id}`;
}

export function estAttributionEnfant(valeur: string | null | undefined): valeur is AttributionEnfant {
  return typeof valeur === "string" && valeur.startsWith(PREFIXE_ENFANT) && valeur.length > PREFIXE_ENFANT.length;
}

/** L'enfant que désigne une attribution, `undefined` s'il n'est plus sur la fiche. */
export function enfantDeLAttribution<E extends { id?: string }>(
  valeur: string | null | undefined, enfants: readonly E[],
): E | undefined {
  if (!estAttributionEnfant(valeur)) return undefined;
  const id = valeur.slice(PREFIXE_ENFANT.length);
  return enfants.find((e) => e.id === id);
}

/** La personne dont la fiche est ouverte, lue sur l'onglet de
 *  personne AFFICHÉ (celui qu'on a choisi, sinon la personne référente : plus
 *  d'onglet « Foyer » depuis EC-21). `null` quand l'onglet ne désigne pas une
 *  personne de la liste (le détenteur proposé est alors le commun, s'il est permis). */
export function personneDeLOnglet<C extends string>(personnes: readonly C[], onglet: C | null): C | null {
  return onglet !== null && personnes.includes(onglet) ? onglet : null;
}

export function detenteursAutorises<C extends string>(
  ctx: ContexteDetenteur<C>, nature: NatureDetenue,
): C[] {
  return [...ctx.personnes, ...(communPermis(nature) ? [ctx.commun] : [])];
}

export function detenteurParDefaut<C extends string>(
  ctx: ContexteDetenteur<C>, nature: NatureDetenue,
): C {
  const commun = communPermis(nature);
  if (commun && ctx.coupleEnCommunaute && nature.famille === "bien" && nature.type === "Résidence principale") {
    return ctx.commun;
  }
  if (ctx.personneOuverte !== null) return ctx.personneOuverte;
  if (commun) return ctx.commun;
  return ctx.personnes[0] ?? ctx.commun;
}

/** Une ligne posée sans type (le type se choisit après « Ajouter ») : son
 *  détenteur n'a été qu'une proposition faite sans connaître la nature. */
function natureVierge(nature: NatureDetenue): boolean {
  return (nature.famille === "placement" || nature.famille === "bien") && nature.type.trim() === "";
}

/** Le détenteur quand la nature d'une ligne change (type, catégorie) :
 *  - le commun que la nouvelle nature refuse passe au défaut ;
 *  - le premier type choisi pose le vrai défaut, si le détenteur proposé à
 *    l'ajout n'a pas été touché ;
 *  - sinon, le choix du CGP reste. */
export function detenteurApresChangement<C extends string>(
  actuel: C, ctx: ContexteDetenteur<C>, avant: NatureDetenue, apres: NatureDetenue,
): C {
  if (actuel === ctx.commun && !communPermis(apres)) return detenteurParDefaut(ctx, apres);
  if (natureVierge(avant) && actuel === detenteurParDefaut(ctx, avant)) return detenteurParDefaut(ctx, apres);
  return actuel;
}
