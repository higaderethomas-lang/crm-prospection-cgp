/**
 * Le patrimoine net par détenteur, à droite du bandeau « Patrimoine net ».
 * De simples totaux repris des détenteurs déjà saisis : chaque montant que le patrimoine net additionne (ou retranche)
 * part chez son détenteur, et rien d'autre. La somme des contributions est
 * donc le patrimoine net de l'écran, au centime : mêmes biens, mêmes
 * placements (les quatre blocs), mêmes cases d'avant, mêmes sociétés et
 * titres, même passif (`lignesDuPassif`, dont `passifDuBilan` est la somme).
 *
 * Les règles de détention (celles de la ligne du bien,
 * `detenteurDeLaListe`, une seule source) :
 * - un bien à plusieurs détenteurs, tous personnes du foyer (positions
 *   d'avant `personne1` / `personne2` comprises), parts saisies qui font
 *   100 % : sa valeur se partage selon les parts (indivision 70 / 30) ;
 * - en communauté, le bien est commun (« bien détenu à deux »),
 *   même avec des parts 50 / 50 saisies ;
 * - via une SCI : le détenteur de la SCI choisie (`sciDetentrice`), ses
 *   parts si la liste en porte ; SCI pas encore choisie : comme sa ligne, la
 *   liste puis l'attribution du bien (pas de « Non attribué » devant le
 *   client) ; une seule règle, `sciDuBien`, pour
 *   la ligne, les barres, les loyers et l'imprimé
 *   (`bilan_revenus.attribution_effective_du_bien`) ;
 * - sinon (démembrement, société, part manquante) : le détenteur que nomme
 *   la liste, à défaut l'attribution du bien ;
 * - un crédit immobilier rattaché à un bien suit le bien, parts
 *   comprises ; les autres crédits, leur titulaire (`foyer` et `indivision` :
 *   le commun) ;
 * - un actif au nom d'un enfant va à « Enfants » ;
 * - ce qu'aucun détenteur connu ne porte va à « Non attribué » : jamais
 *   deviné, jamais perdu.
 *
 * La résolution d'une attribution stockée (`personne:<id>`, `Monsieur`,
 * position...) reste à l'écran (`cibleAttribution`) : ce module la reçoit.
 */
import { estCreditImmobilier, lignesDuPassif, PREFIXE_BIEN, type Credit } from "@/lib/bilan-credits";
import { BLOCS_FINANCIERS, blocDuPlacement, encoursDuPlacement, valeurDActif, type BlocPlacement } from "@/lib/bilan-patrimoine";
import type { ParametresBilan } from "@/lib/bilan-revenus";
import { estAttributionEnfant } from "@/lib/detenteur";
import { lignesRemplies } from "@/lib/detenteurs-bien";
import { CLE_NON_ATTRIBUE } from "@/lib/repartition-par-personne";

export const CLE_COMMUN = "Commun";
export const CLE_ENFANTS = "enfants";

export interface ResolutionDetenteurs {
  /** Les clés des personnes du foyer (pastilles, sans « Commun »). */
  personnes: readonly string[];
  /** La cible d'une attribution stockée : une personne, « Commun », `enfant:<id>`, ou `null`. */
  cibleDe: (attribution: string | undefined) => string | null;
  /** La personne derrière une position de crédit (`personne1`, `personne2`). */
  cleDePosition: (position: "personne1" | "personne2") => string | null;
  /** Où va le commun : « Commun » ; la personne seule quand elle n'est pas
   *  mariée (rien n'y est « en commun », l'écran ne le dit nulle part). */
  commun?: string;
}

type Part = { cle: string; part: number };

/** La détention d'un bien telle que sa fenêtre la saisit (`DetailBien`). */
export interface DetentionBien {
  modeDetention?: string;
  /** « Via une SCI » : la société du foyer qui porte le bien (`societe:<id>`). */
  sciDetentrice?: string;
  detenteurs?: { ref?: string; part?: string; droit?: string }[];
}

/** La société qui porte un bien « Via une SCI », quand elle est choisie et
 *  existe encore ; sinon `undefined` : le bien se lit comme sa ligne. Jumelle
 *  de `bilan_revenus.sci_du_bien`. */
export function sciDuBien<S extends { id?: string }>(bien: DetentionBien, societes: readonly S[]): S | undefined {
  if (bien.modeDetention !== "sci" || !bien.sciDetentrice) return undefined;
  return societes.find((s) => !!s.id && `societe:${s.id}` === bien.sciDetentrice);
}

/** L'attribution qui porte un bien sans parts exploitables : celle de sa SCI
 *  choisie, sinon la sienne. Jumelle de
 *  `bilan_revenus.attribution_effective_du_bien`. */
export function attributionEffectiveDuBien<A extends string | undefined>(
  bien: DetentionBien & { attribution?: A }, societes: readonly { id?: string; attribution?: A }[],
): A | undefined {
  const sci = sciDuBien(bien, societes);
  return sci ? sci.attribution : bien.attribution;
}

/** La personne du foyer qu'une ligne de détenteur désigne, ou `null` (société,
 *  saisie libre, enfant). Une position d'avant (`personne1`) se résout comme
 *  une attribution (`cibleDe`) ; une autre référence ne se résout pas : la
 *  lecture d'une civilité y verrait « Madame » (`cibleAttribution`). */
export function personneDuDetenteur(
  ref: string | undefined,
  resolution: Pick<ResolutionDetenteurs, "personnes" | "cibleDe">,
): string | null {
  if (!ref || !(ref === "personne1" || ref === "personne2" || ref.startsWith("personne:"))) return null;
  const cible = resolution.cibleDe(ref);
  return cible !== null && resolution.personnes.includes(cible) ? cible : null;
}

/** Le détenteur d'un bien que dit sa liste de détenteurs : une personne du
 *  foyer seule, ou le commun quand deux personnes du foyer y sont. `null`
 *  quand la liste ne se traduit pas : vide, une société, une saisie libre, un
 *  démembrement (usufruit et nue-propriété ne font pas un commun). La ligne du
 *  bien (`FicheClient`) et les barres lisent cette seule règle. */
export function detenteurDeLaListe(
  bien: DetentionBien, resolution: Pick<ResolutionDetenteurs, "personnes" | "cibleDe">,
): string | null {
  // La ligne posée vide par « Ajouter un détenteur » ne compte pas.
  const detenteurs = lignesRemplies(bien.detenteurs ?? []);
  if (detenteurs.length === 0 || bien.modeDetention === "nue_propriete" || bien.modeDetention === "usufruit") return null;
  /* Un droit démembré saisi (mode changé depuis) : toujours pas un commun. */
  if (detenteurs.some((d) => d.droit)) return null;
  const personnes = detenteurs.map((d) => personneDuDetenteur(d.ref, resolution));
  if (personnes.some((p) => p === null)) return null;
  const distinctes = new Set(personnes as string[]);
  return distinctes.size === 1 ? [...distinctes][0] : CLE_COMMUN;
}

/** Les parts qui partagent un bien entre les personnes du foyer, ou `null` :
 *  la liste ne nomme pas deux personnes (`detenteurDeLaListe`), une part
 *  manque ou ne fait pas 100 %, un droit démembré, ou le bien est en
 *  communauté (commun au couple quelles que soient les parts saisies). */
export function partsDesDetenteurs(
  bien: DetentionBien, resolution: Pick<ResolutionDetenteurs, "personnes" | "cibleDe">,
  enNombre: (montant: string) => number,
): Part[] | null {
  if (bien.modeDetention === "communaute" || detenteurDeLaListe(bien, resolution) !== CLE_COMMUN) return null;
  const detenteurs = lignesRemplies(bien.detenteurs ?? []);
  const parts = detenteurs.map((d) => ({ cle: personneDuDetenteur(d.ref, resolution) as string, part: enNombre(d.part ?? "") }));
  const somme = parts.reduce((s, p) => s + p.part, 0);
  if (!parts.every((p) => p.part > 0) || Math.abs(somme - 100) > 0.5) return null;
  return parts.map((p) => ({ cle: p.cle, part: p.part / somme }));
}

export interface EntreePatrimoineNet {
  biens: (DetentionBien & { valeur?: string; creditRestant?: string; attribution?: string })[];
  /** Toutes les lignes de `placementsFinanciers`, les quatre blocs. */
  placements: { encours?: string; attribution?: string; bloc?: BlocPlacement; type?: string }[];
  /** Les anciennes cases de liquidités, déjà rendues à leur détenteur. */
  liquidites: { cle: string | null; montant: number }[];
  /** La quote-part directe de chaque société (`quotePartSociete`). */
  /** `id` : la SCI qu'un bien désigne (`sciDetentrice`). */
  societes: { montant: number; attribution?: string; id?: string }[];
  titres: { valeur?: string; attribution?: string }[];
  credits: Credit[];
  parametres?: ParametresBilan;
  au?: Date;
}

export function contributionsDuPatrimoineNet(
  entree: EntreePatrimoineNet,
  resolution: ResolutionDetenteurs,
  enNombre: (montant: string) => number,
): { cle: string; montant: number }[] {
  const commun = resolution.commun ?? CLE_COMMUN;
  const cleDe = (cible: string | null): string => {
    if (cible === null) return CLE_NON_ATTRIBUE;
    if (estAttributionEnfant(cible)) return CLE_ENFANTS;
    if (cible === CLE_COMMUN) return commun;
    if (resolution.personnes.includes(cible)) return cible;
    return CLE_NON_ATTRIBUE;
  };
  const deLAttribution = (attribution: string | undefined) => cleDe(resolution.cibleDe(attribution));

  const partsDuBien = (bien: EntreePatrimoineNet["biens"][number]): Part[] => {
    const parts = partsDesDetenteurs(bien, resolution, enNombre);
    if (parts) return parts;
    /* Le détenteur de la SCI choisie, jamais l'attribution par défaut du
       bien. SCI pas encore choisie : le bien se lit comme sa ligne. */
    const sci = sciDuBien(bien, entree.societes);
    if (sci) return [{ cle: deLAttribution(sci.attribution), part: 1 }];
    const nomme = detenteurDeLaListe(bien, resolution);
    return [{ cle: nomme !== null ? cleDe(nomme) : deLAttribution(bien.attribution), part: 1 }];
  };
  const partsDuTitulaire = (titulaire: string): Part[] => {
    if (titulaire === "personne1" || titulaire === "personne2") {
      return [{ cle: cleDe(resolution.cleDePosition(titulaire)), part: 1 }];
    }
    return [{ cle: titulaire === "foyer" || titulaire === "indivision" ? commun : CLE_NON_ATTRIBUE, part: 1 }];
  };
  const reparti = (montant: number, parts: Part[]) => parts.map((p) => ({ cle: p.cle, montant: montant * p.part }));

  const rangDuBien = (credit: Credit): number | null => {
    if (!credit.bien_id?.startsWith(PREFIXE_BIEN) || !estCreditImmobilier(credit)) return null;
    const rang = Number(credit.bien_id.slice(PREFIXE_BIEN.length));
    return Number.isInteger(rang) && entree.biens[rang] ? rang : null;
  };
  const passif = lignesDuPassif(entree.credits, entree.biens, entree.parametres, entree.au)
    .flatMap(({ montant, credit, bienRang }) => {
      const rang = credit ? rangDuBien(credit) : bienRang ?? null;
      const duBien = rang !== null ? partsDuBien(entree.biens[rang]) : null;
      /* Un bien sans détenteur connu ne donne pas le sien ; le crédit garde son titulaire. */
      const parts = duBien && !(credit && duBien.length === 1 && duBien[0].cle === CLE_NON_ATTRIBUE) ? duBien
        : credit ? partsDuTitulaire(credit.titulaire) : [{ cle: CLE_NON_ATTRIBUE, part: 1 }];
      return reparti(-montant, parts);
    });

  /* La même lecture que les totaux (`totalImmo`,
     `patrimoineFinancier`) ; seul un découvert en disponibilités est négatif. */
  return [
    ...entree.biens.flatMap((bien) => reparti(valeurDActif(bien.valeur, enNombre), partsDuBien(bien))),
    /* Seuls les placements que compte le total
       (`patrimoineFinancier`) ; un bloc hors des quatre (donnée d'avant) n'entre
       ni au total ni dans ses barres. */
    ...entree.placements.filter((p) => BLOCS_FINANCIERS.includes(blocDuPlacement(p)))
      .map((p) => ({ cle: deLAttribution(p.attribution), montant: encoursDuPlacement(p, enNombre) })),
    ...entree.liquidites.map(({ cle, montant }) => ({ cle: cleDe(cle), montant })),
    ...entree.societes.map((s) => ({ cle: deLAttribution(s.attribution), montant: s.montant })),
    ...entree.titres.map((t) => ({ cle: deLAttribution(t.attribution), montant: valeurDActif(t.valeur, enNombre) })),
    ...passif,
  ];
}
