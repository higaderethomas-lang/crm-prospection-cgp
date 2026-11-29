/**
 * Le GROUPE de sociétés d'un dirigeant : qui détient qui, dans quel ordre le
 * lire, et à quelle profondeur le dessiner.
 *
 * Détention en direct ou par une autre société déjà créée, pour rattacher
 * les sociétés entre elles, deux tableaux générés automatiquement et un
 * schéma des liens de détention. Les trois lisent la MÊME chaîne de détention : elle vit donc
 * ici et non dans chacun d'eux, sinon le schéma et le tableau finiraient par
 * ne plus raconter la même structure.
 *
 * Rien ne se stocke de ce qui est calculé ici. Un tableau de synthèse
 * enregistré serait une seconde vérité, qui divergerait de la première
 * correction faite sur une société.
 */
import { montantEnNombre, nombreSansMilliers } from "@/lib/formats";
import type { SocietePro } from "@/pages/FicheClient";

/** La valeur de menu qui dit « détenue en direct par la personne physique ».
 *
 *  Un jeton, et non la chaîne vide : Radix refuse `value=""` sur un
 *  `SelectItem` (elle lui sert à dire « rien de choisi »). Le stockage, lui,
 *  garde bien la chaîne vide - « en direct » est l'absence de détenteur, pas
 *  un détenteur nommé `direct`. */
export const DETENTION_DIRECTE = "direct";

/** Un lien de détention : qui détient, et à quelle hauteur. `detenuPar`
 *  vide = la personne physique, en direct ; sinon l'`id` d'une autre société
 *  de la liste. */
export type Detention = { detenuPar: string; parts: string };

/** LA RACINE d'une société : la personne physique qui la détient « en
 *  direct », ou le foyer entier quand elle est commune.
 *
 *  Le schéma et le tableau ne partent pas tous deux du premier membre du
 *  foyer, sinon la société du conjoint (`attribution: personne2`) se lirait
 *  comme la sienne. C'est l'`attribution` de la société qui désigne sa racine (`racineDetention`,
 *  `pages/FicheClient`), même règle qu'au serveur. `rang` ordonne la rangée
 *  du haut : les membres dans l'ordre du foyer, le foyer en dernier. */
export type RacineDetention = { cle: string; libelle: string; foyer: boolean; rang: number };

/** Les racines distinctes d'une liste de sociétés, dans l'ordre de la
 *  rangée du haut du schéma. */
export function racinesDe(
  societes: SocietePro[], racineDe: (societe: SocietePro) => RacineDetention,
): RacineDetention[] {
  const parCle = new Map<string, RacineDetention>();
  for (const societe of societes) {
    const racine = racineDe(societe);
    if (!parCle.has(racine.cle)) parCle.set(racine.cle, racine);
  }
  return [...parCle.values()].sort((a, b) => a.rang - b.rang);
}

/** TOUS les liens de détention d'une société, le principal en tête.
 *
 *  Une SCI a besoin de deux associés : la holding en détient 95 % et la
 *  personne physique 5 % en direct. Le
 *  couple `detenuPar` / `parts` reste le lien principal, tel que toutes les
 *  fiches le portent ; `autresDetenteurs` porte les
 *  suivants. Une seule liste à lire ici, et c'est elle que le schéma, les
 *  tableaux et la quote-part parcourent : aucun des trois ne doit oublier
 *  un associé que l'autre dessine. */
export function detentionsDe(societe: SocietePro): Detention[] {
  return [
    { detenuPar: societe.detenuPar ?? "", parts: societe.parts ?? "" },
    ...(societe.autresDetenteurs ?? []).map((d) => ({
      detenuPar: d.detenuPar ?? "", parts: d.parts ?? "",
    })),
  ];
}

/** Un pourcentage saisi (« 95 », « 95 % », « 33,3 ») en nombre ; `null`
 *  quand la case est vide. Même lecture qu'au serveur (`part_saisie`, qui
 *  passe par `depuis_saisie`) : « 1e1 » ou « 0x14 », que `Number()` lisait 10
 *  et 20, ne sont pas des parts et valent 0, la société entière des deux
 *  côtés. */
function pourcentage(valeur: string): number | null {
  const sansSigne = valeur.replace(/\s|%/g, "");
  if (sansSigne === "") return null;
  const propre = nombreSansMilliers(sansSigne).replace(",", ".");
  return /^[-+]?(\d+\.?\d*|\.\d+)$/.test(propre) ? Number(propre) : 0;
}

/** Le pourcentage TOTAL détenu par la personne physique, tous liens
 *  confondus : 95 % par la holding et 5 % en direct font 100 %. C'est lui
 *  que la quote-part et le tableau lisent. Une case vide compte pour zéro,
 *  et un total sans aucune case saisie reste `null` : « pas dit » n'est pas
 *  zéro. */
export function partsTotales(societe: SocietePro): number | null {
  const saisies = detentionsDe(societe)
    .map((d) => pourcentage(d.parts))
    .filter((p): p is number => p !== null);
  if (saisies.length === 0) return null;
  return saisies.reduce((total, p) => total + p, 0);
}

/** Le pourcentage détenu EN DIRECT par le foyer, somme des liens sans
 *  `detenuPar` : lui seul entre dans la quote-part (les liens ne
 *  s'additionnent pas). Ce qui est détenu via une holding est
 *  déjà dans la valorisation de celle-ci. `null` sans aucun lien direct ;
 *  `0` quand les liens directs existent sans pourcentage saisi. Même règle
 *  qu'au serveur (`societes_fiche.part_directe`). */
export function partsDirectes(societe: SocietePro): number | null {
  const directs = detentionsDe(societe).filter((d) => !d.detenuPar);
  if (directs.length === 0) return null;
  return directs
    .map((d) => pourcentage(d.parts))
    .filter((p): p is number => p !== null)
    .reduce((total, p) => total + p, 0);
}

/** La valorisation d'une société ramenée à ce que le foyer en détient EN
 *  DIRECT : 33 % d'une société valorisée 2 M comptent 33 % x 2 M au
 *  patrimoine net, pas 2 M. Une société détenue seulement via une holding ne
 *  pèse rien de plus ; un lien direct sans pourcentage vaut la
 *  société entière, sauf sur une société rattachée ; une part hors ]0 ; 100] laisse la valorisation entière,
 *  c'est une saisie qu'on ne sait pas interpréter. Même règle qu'au serveur
 *  (`donnees_bilan._quote_part_societe`). */
export function quotePartSociete(
  societe: {
    valorisation?: string; parts?: string; detenuPar?: string;
    autresDetenteurs?: SocietePro["autresDetenteurs"]; societeFicheId?: string;
  },
): number {
  // Le lecteur des montants de la fiche, milliers ponctuels compris
  // (« 1.500.000 » ne doit pas se lire 1,5).
  const valorisation = montantEnNombre(String(societe.valorisation ?? ""));
  const part = partsDirectes(societe as SocietePro);
  if (part === null) return 0;
  /* Une société rattachée porte la valorisation de toute la société : sans
     part dite, on ne la prête pas entière à ce foyer. */
  if (!part && societe.societeFicheId) return 0;
  if (part <= 0 || part > 100) return valorisation;
  return (valorisation * part) / 100;
}

/** Cette société est-elle une holding ?
 *
 *  UNE SEULE source, la nature réelle du bloc 02. Le volet holding du
 *  formulaire, l'ordre des tableaux de synthèse et la lecture du schéma la
 *  lisent tous ; un second champ à cocher aurait permis d'être une
 *  exploitation ET une holding, et les trois surfaces auraient fini par ne
 *  plus dire la même chose. */
export function estHolding(societe: SocietePro): boolean {
  return societe.nature === "holding";
}

/** TOUTES les sociétés qui détiennent celle-ci, par n'importe quel lien.
 *  Les liens directs (personne physique) et les détenteurs disparus n'y
 *  figurent pas : ce sont les noeuds du schéma, et la personne physique en
 *  est la racine, pas un noeud parmi d'autres. */
export function detenteursDe(
  societes: SocietePro[], societe: SocietePro,
): SocietePro[] {
  const trouvees: SocietePro[] = [];
  for (const lien of detentionsDe(societe)) {
    if (!lien.detenuPar) continue;
    const detenteur = societes.find((s) => s.id === lien.detenuPar);
    if (detenteur && !trouvees.includes(detenteur)) trouvees.push(detenteur);
  }
  return trouvees;
}

/** `candidat` détient-il `cible`, directement ou par une chaîne ?
 *
 *  Sert à interdire un CYCLE : proposer à A d'être détenue par B alors que B
 *  descend déjà de A produit une boucle que ni le tableau ni le schéma ne
 *  savent dessiner, et que le conseiller ne peut pas défaire depuis l'écran.
 *  Tous les liens comptent, pas le seul principal : une descendante par un
 *  lien complémentaire ferait un cycle tout aussi indémêlable. `vues` borne
 *  la marche sur un cycle déjà écrit dans une fiche : on ne boucle pas pour
 *  signaler qu'on boucle. */
export function detientEnAmont(
  societes: SocietePro[], candidat: SocietePro, cible: SocietePro,
): boolean {
  const vues = new Set<SocietePro>();
  const aVisiter: SocietePro[] = [candidat];
  while (aVisiter.length > 0) {
    const courante = aVisiter.pop()!;
    if (vues.has(courante)) continue;
    vues.add(courante);
    if (courante.id && courante.id === cible.id) return true;
    aVisiter.push(...detenteursDe(societes, courante));
  }
  return false;
}

/** Les sociétés qu'on peut proposer comme détentrices de la `i`-ème.
 *
 *  Trois exclusions, chacune pour sa raison : elle-même (une société ne se
 *  détient pas), celles qui n'ont pas encore d'identifiant (le lien se fait
 *  sur l'identifiant, jamais sur le nom, qui se renomme), et celles qui
 *  descendent déjà d'elle (cycle). */
export function detenteursPossibles(
  societes: SocietePro[], i: number,
): SocietePro[] {
  const cible = societes[i];
  if (!cible) return [];
  return societes.filter((autre, idx) =>
    idx !== i && !!autre.id && !detientEnAmont(societes, autre, cible),
  );
}

/** À quelle profondeur de détention se trouve une société : 0 quand la
 *  personne physique la détient en direct, 1 sous une holding, et ainsi de
 *  suite. C'est la RANGÉE du schéma.
 *
 *  Sous son détenteur le plus PROFOND : une SCI tenue à 95 % par la holding
 *  et à 5 % en direct se dessine sous la holding, et les deux flèches
 *  descendent vers elle. */
export function profondeurDe(
  societes: SocietePro[], societe: SocietePro,
): number {
  const mesurer = (courante: SocietePro, vues: Set<SocietePro>): number => {
    if (vues.has(courante)) return 0;
    const suivantes = new Set(vues).add(courante);
    const detenteurs = detenteursDe(societes, courante);
    if (detenteurs.length === 0) return 0;
    return 1 + Math.max(...detenteurs.map((d) => mesurer(d, suivantes)));
  };
  return mesurer(societe, new Set());
}

/** L'ordre des deux tableaux de synthèse, et leur NUMÉROTATION, EN RANGS
 *  dans la liste saisie.
 *
 *  Le PDF le demande ainsi : « holding en première ligne ». Les deux tableaux
 *  partagent la même numérotation, donc le même ordre : « Société 2 » doit
 *  désigner la même entité dans les deux, sans quoi le conseiller lit le
 *  mandat de l'une en face de la forme de l'autre.
 *
 *  Par le RANG et non par des copies triées : le tableau est éditable,
 *  et trier des copies aurait fait corriger la
 *  holding en croyant corriger la fille.
 *
 *  Tri STABLE : à statut égal, l'ordre de saisie est conservé. Il est celui
 *  du formulaire juste au-dessus, et deux ordres différents pour la même
 *  liste se lisent comme deux listes. */
export function ordreSyntheseRangs(societes: SocietePro[]): number[] {
  return societes
    .map((societe, rang) => ({ societe, rang }))
    .sort((a, b) => {
      const holdingA = estHolding(a.societe) ? 0 : 1;
      const holdingB = estHolding(b.societe) ? 0 : 1;
      return holdingA - holdingB || a.rang - b.rang;
    })
    .map(({ rang }) => rang);
}

