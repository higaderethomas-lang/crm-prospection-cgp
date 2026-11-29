/**
 * Ce que la fiche société MANIPULE : ses types, ses listes fermées, et les
 * deux fonctions qui les servent.
 *
 * Les listes se lisent dans plusieurs cartes : les laisser dans l'écran
 * obligerait chaque carte à les recevoir en paramètre.
 */
import { montantEnNombre } from "@/lib/formats";
import { detentionsDe } from "@/lib/groupe-societes";
import { nomComplet } from "@/lib/noms";
import type { ExerciceSociete } from "@/lib/exercices-societe";
import type { SocietePro } from "@/pages/FicheClient";
import { OBJECTIFS_PERSONNE_MORALE, reprendreObjectifs, type LigneObjectif } from "@/lib/objectifs";

/** Un montant saisi vers un nombre, par le lecteur des montants du produit
 *  (`montantEnNombre`) : milliers à espaces ou à points, décimale à la
 *  virgule. `parseFloat` lirait « 100,60 » 100 et perdrait les centimes que
 *  `ChampMontant` stocke. */
export const parseNum = (s: string) => montantEnNombre(s);

/* ── Les listes fermées du PDF ─────────────────────────────────────────── */

/** Bloc 03 : la case du bulletin de l'assureur. Elle ne se déduit pas de la
 *  forme juridique, elle se coche. */
export const REGIMES_FISCAUX = [
  "PM patrimoniale soumise à l'IS",
  "PM non patrimoniale soumise à l'IS",
  "Société de personne « translucide »",
  "PM sans but lucratif soumise à l'IS",
];
export const IMPOSITION_ASSOCIES = ["Associés imposés à l'IS", "Associés imposés à l'IR"];

/** Bloc 04 : les supports de trésorerie, dans l'ordre du document. */
export const SUPPORTS_TRESORERIE = [
  "Compte courant bancaire",
  "Compte à terme / DAT",
  "Livret ou compte rémunéré",
  "OPCVM monétaires",
  "Compte-titres",
  "Contrat de capitalisation existant",
  "Autre",
];
export const HORIZONS_EXCEDENT = [
  "Moins d'1 an", "1 à 3 ans", "3 à 5 ans", "5 à 8 ans", "Plus de 8 ans",
  "Non défini",
];

/** Bloc 05 : les concours financiers. Le crédit-bail y figure exprès. */
export const CONCOURS_DETTE = [
  "Emprunt bancaire 1",
  "Emprunt bancaire 2",
  "Crédit-bail mobilier",
  "Crédit-bail immobilier",
  "Découvert autorisé",
  "Affacturage / Dailly",
  "Prêt garanti par l'État",
  "Dette d'acquisition (LBO)",
  "Autre",
];

/** Bloc 06. Les cinq premiers valent sur une exploitation comme sur une
 *  holding ; les quatre derniers ne prennent leur sens que sur une holding
 *  Propositions du menu de `TableauObjectifs` : la distinction
 *  exploitation/holding ne s'affiche pas. */
export const OBJECTIFS_CONTRAT = [
  "Valoriser une trésorerie structurellement excédentaire",
  "Constituer une réserve de sécurité rémunérée",
  "Améliorer le résultat de l'entreprise",
  "Utiliser le contrat comme instrument de garantie",
  "Arbitrer entre distribuer et capitaliser",
  "Faire de la holding un véhicule d'investissement à part entière",
  "Se constituer des revenus complémentaires",
  "Se constituer un capital hors de l'entreprise opérationnelle",
  "Diversifier hors immobilier",
];

/** Ce que l'audit du dirigeant porte sur une société. Tout est optionnel :
 *  l'audit se remplit au rythme des rendez-vous, la fiche société n'attend
 *  pas qu'il soit complet pour exister. */
export type SocieteAudit = {
  id?: string; nom?: string; forme?: string; activite?: string;
  nature?: string;
  parts?: string; detenuPar?: string; valorisation?: string;
  /** Les liens au-delà du principal : la carte de qualification les
   *  lit tous, comme le tableau du dirigeant. */
  autresDetenteurs?: SocietePro["autresDetenteurs"];
  siret?: string; siegeAdresse?: string; siegeCodePostal?: string;
  siegeCommune?: string; dateCreation?: string; dateCloture?: string;
  banquePrincipale?: string;
  /* LE TYPE PARTAGÉ, et non une liste de champs recopiée : une copie
     oublierait des champs (résultat courant avant impôt, impôt sur les
     sociétés, BFR, matelas de sécurité), saisis à l'audit et perdus à la
     lecture. `Partial` parce qu'un audit se remplit au rythme des
     rendez-vous : un exercice à moitié saisi est l'état normal. */
  exercices?: Partial<ExerciceSociete>[];
  holdingRevenusCommerciaux?: string; holdingRevenusDividendes?: string;
  holdingPartCommerciale?: string; remontees?: string;
  mandatExerce?: string; statutSocialDirigeant?: string;
  remunerationDirigeant?: string; dividendesPercus?: string;
};

/** Qui détient la société : la société du lien principal quand il est seul ;
 *  tous les liens, chacun avec sa part, quand il y en a plusieurs. Ne nommer
 *  que la société principale tairait la part détenue en direct que
 *  « Parties prenantes » affiche. `lignes` : les sociétés du
 *  bilan du dirigeant, où se lit le nom d'une holding. */
export function nomDesDetenteurs(societe: SocieteAudit | undefined, lignes: SocieteAudit[]): string {
  if (!societe) return "";
  const liens = detentionsDe(societe as SocietePro);
  const nommer = (id: string) => (id ? lignes.find((l) => l.id === id)?.nom ?? "" : "En direct");
  if (liens.length === 1) return liens[0].detenuPar ? nommer(liens[0].detenuPar) : "";
  return liens
    .map((l) => {
      const part = l.parts.trim();
      return [nommer(l.detenuPar), part && (part.endsWith("%") ? part : `${part} %`)].filter(Boolean).join(" ");
    })
    .join(" · ");
}

/** LE MENU « FORME JURIDIQUE », dans son
 *  ordre : « EI · Micro-entreprise · EURL · SASU · SARL · SAS · SA · SNC ·
 *  Sociétés civiles · Autre (avec champ libre) ». Il remplace la saisie libre
 *  suggérée par un `<datalist>`.
 *
 *  « Autre » n'est pas dans la liste : c'est le choix qui ouvre le champ
 *  libre (`ChampFormeJuridique`). Une valeur déjà en base hors de ce menu
 *  (« SELARL », « SCI », saisie libre d'avant) n'est jamais réécrite : elle se
 *  lit « Autre » et son texte. */
export const FORMES_JURIDIQUES_SOCIETE: readonly string[] = [
  "EI", "Micro-entreprise", "EURL", "SASU", "SARL", "SAS", "SA", "SNC", "Sociétés civiles",
];

/** Le choix du menu qui ouvre le champ libre ; il ne se stocke pas. */
export const FORME_JURIDIQUE_AUTRE = "Autre";

/** Les libellés de nature, repris de l'audit pour que le mot soit le même
 *  des deux côtés. */
/* La nature réelle d'une société, telle que le PDF la fait cocher. Le libellé
   garde l'explication : c'est elle qui fait la différence entre deux SAS, pas
   la forme juridique. */
export const NATURES_SOCIETE: { cle: string; libelle: string }[] = [
  { cle: "exploitation", libelle: "Société d'exploitation - activité directe" },
  { cle: "holding", libelle: "Holding - détient des participations, pas d'activité directe" },
  { cle: "civile", libelle: "Société civile (SC, SCI, SCP)" },
  { cle: "coquille", libelle: "Coquille vide - plus d'activité ou participations cédées" },
  { cle: "osbl", libelle: "Organisme sans but lucratif (association, fondation)" },
];

/* Les objectifs POUR L'ENTREPRISE (audit dirigeant, bloc 04) : la liste des
   personnes morales. */
export const OBJECTIFS_ENTREPRISE: readonly string[] = OBJECTIFS_PERSONNE_MORALE;


export type LigneTresorerie = {
  support: string; etablissement: string; montant: string;
  rendement: string; echeance: string;
};
export type LigneDette = {
  concours: string; etablissement: string; crd: string; taux: string;
  echeance: string; mensualite: string;
};
/** Ce que la fiche société stocke en propre : les blocs 03 à 06. Le bloc 07
 *  (bénéficiaires effectifs) n'y vit pas : ce sont des
 *  personnes du CRM reliées par une table de liaison, servies par
 *  `listerBeneficiaires` (`@/lib/api-base-client`), jamais par le JSONB. */
export type DonneesSociete = {
  /** Portrait cumulatif du client. MÊME CLÉ que la fiche physique : le back
   *  l'écrit sous ce nom dans le bilan de la personne visée, une société
   *  incluse. */
  connaissanceClient: string;
  codeApe: string; effectif: string; telephone: string; email: string;
  objetSocial: string; objetPlacementPresent: string;
  qualiteRepresentant: string; pouvoirsSuffisants: string;
  regimeFiscal: string; impositionAssocies: string;
  tresorerie: LigneTresorerie[];
  tresorerieTotale: string; excedentAReorienter: string; horizonExcedent: string;
  dettes: LigneDette[];
  totalDettes: string; commentaireDettes: string;
  /** LES OBJECTIFS RETENUS, EN LIGNES : chaque objectif porte son horizon
   *  et son montant envisagé. Ils remplacent la ligne unique `objectifPrincipal /
   *  horizonPlacement /
   *  montantEnvisage`, qui ne pouvait porter qu'un objectif, et la part de
   *  trésorerie engagée, retirée à ce niveau. Même structure que les
   *  objectifs de la personne physique. */
  objectifsOperation: LigneObjectif[];
  /* `objectifPrincipal`, `horizonPlacement`, `montantEnvisage` et
     `partTresorerieEngagee` NE SONT PLUS DANS CE TYPE. Une
     fiche déjà remplie les porte encore dans son JSONB : `reprendreDonnees`
     replie les trois premiers en une ligne du tableau, et l'objet stocké
     n'est jamais réduit (l'enregistrement renvoie ce qu'il a reçu).

     `objectifsContrat` (les cases) et `objectifAutre` (le champ libre) LES
     REJOIGNENT : plus de liste à cocher, seulement « Ajouter un
     objectif ». Même geste, même raison : `reprendreDonnees` replie chaque case cochée (et
     l'« Autre » s'il est rempli) en une ligne du tableau, sans horizon ni
     montant puisque les cases n'en portaient pas. */
  motsDuClient: string;
};

/** Ce que reçoit une carte qui SAISIT : l'état de la fiche, et de quoi y
 *  poser une valeur.
 *
 *  L'état et l'enregistrement automatique restent dans l'écran, jamais dans
 *  une carte : c'est ce qui fera survivre une saisie au changement d'onglet,
 *  quand la carte sera démontée et remontée. */
export type ProprietesCarte = {
  donnees: DonneesSociete;
  poser: <K extends keyof DonneesSociete>(cle: K, valeur: DonneesSociete[K]) => void;
};

export function donneesVierges(): DonneesSociete {
  return {
    connaissanceClient: "",
    codeApe: "", effectif: "", telephone: "", email: "",
    objetSocial: "", objetPlacementPresent: "",
    qualiteRepresentant: "", pouvoirsSuffisants: "",
    regimeFiscal: "", impositionAssocies: "",
    /* AUCUN SUPPORT D'AVANCE : pas de trous, et surtout pas de lignes vides
       dans l'export PDF. Le
       conseiller les ajoute un par un, comme les placements du bilan
       personnel. */
    tresorerie: [],
    tresorerieTotale: "", excedentAReorienter: "", horizonExcedent: "",
    /* AUCUNE DETTE D'AVANCE non plus : comme la trésorerie, les dettes
       s'ajoutent avec un « + ». Une grille complète des neuf concours ferait
       quarante-cinq cases vides pour un dirigeant qui a un emprunt.
       Même patron que le bloc 04, et même raison : pas de trous à l'écran,
       pas de lignes vides dans un document qui reprendrait le tableau. */
    dettes: [],
    totalDettes: "", commentaireDettes: "",
    objectifsOperation: [],
    motsDuClient: "",
  };
}

/** Un support de trésorerie vierge, tel que le bouton « + » le pose. Le
 *  support se choisit sur la ligne : une ligne posée sans support ne vaut
 *  pas moins qu'une ligne sans montant, les deux se remplissent. */
export function supportVierge(): LigneTresorerie {
  return { support: "", etablissement: "", montant: "", rendement: "", echeance: "" };
}

/** Une dette vierge, telle que le bouton « + » la pose. Le
 *  concours se choisit sur la ligne, comme le support au-dessus. */
export function detteVierge(): LigneDette {
  return {
    concours: "", etablissement: "", crd: "", taux: "", echeance: "", mensualite: "",
  };
}

/** LES CASES QUI FONT QU'UNE LIGNE DIT QUELQUE CHOSE, par tableau. Le
 *  libellé (support, concours) n'en est pas une : seul, il ne dit rien de la
 *  société. Mêmes listes qu'au serveur (`services/societes_fiche.py`), qui
 *  épure à l'écriture ce que l'écran cesse de montrer à la lecture. */
const CASES_SUPPORT = ["etablissement", "montant", "rendement", "echeance"];
const CASES_DETTE = ["etablissement", "crd", "taux", "echeance", "mensualite"];

function renseignees<T extends { [k: string]: string }>(
  lignes: T[] | undefined, cases: string[],
): T[] {
  return (lignes ?? []).filter((l) => cases.some((c) => (l[c] ?? "").trim() !== ""));
}

/** Les supports qui portent au moins une valeur. */
function supportsRenseignes(lignes: LigneTresorerie[] | undefined): LigneTresorerie[] {
  return renseignees(lignes, CASES_SUPPORT);
}

/** Les dettes qui portent au moins une valeur. */
function dettesRenseignees(lignes: LigneDette[] | undefined): LigneDette[] {
  return renseignees(lignes, CASES_DETTE);
}

/** Ce que le serveur détient, rendu complet et prêt à l'écran.
 *
 *  REPRISE DES FICHES ANCIENNES : elles portent la grille des
 *  sept supports et des neuf concours, presque tous vides. Les lignes
 *  sans rien de saisi ne sont pas montrées (le serveur les retire à la
 *  prochaine écriture, `epurer_lignes_vides`) ; tout ce qui a été saisi
 *  reste, à sa place. */
export function reprendreDonnees(stockees: Partial<DonneesSociete>): DonneesSociete {
  const complet = { ...donneesVierges(), ...stockees };
  return {
    ...complet,
    tresorerie: supportsRenseignes(complet.tresorerie),
    dettes: dettesRenseignees(complet.dettes),
    objectifsOperation: objectifsRepris(stockees),
    /* LES TROIS CLÉS D'AVANT SONT VIDÉES PAR LA REPRISE, et c'est le geste
       qui rend la reprise DÉFINITIVE. Sans lui,
       elles survivraient dans la charge du PUT (l'écran renvoie l'objet
       entier) et `objectifsRepris` les remonterait à chaque ouverture : un
       objectif migré puis supprimé reviendrait au rechargement suivant.
       Leur contenu n'est pas perdu, il est dans le tableau. */
    objectifPrincipal: "",
    horizonPlacement: "",
    montantEnvisage: "",
    // Même geste pour les anciennes cases et l'« Autre » : cf. le
    // commentaire de `objectifsOperation` sur le type, juste au-dessus.
    objectifsContrat: [],
    objectifAutre: "",
  } as DonneesSociete;
}

/** LA REPRISE D'UNE FICHE RELUE SOUS LES DOIGTS DU CONSEILLER.
 *
 *  Le renommage de la raison sociale et la désignation d'un signataire
 *  invalident la clé de cette fiche, elle est relue. Reposer la version du
 *  serveur PAR-DESSUS la saisie en cours, sans envoi et sans signal, ferait
 *  disparaître un support de trésorerie ajouté deux secondes plus tôt.
 *
 *  Même règle que `rebaserExercices` et que la fiche client : une
 *  clé MODIFIÉE depuis la dernière lecture garde la valeur de l'écran, une
 *  clé qu'on n'a pas touchée prend celle du serveur. La comparaison se fait
 *  sur le JSON : les valeurs sont des chaînes, des listes de chaînes et des
 *  listes de lignes, jamais des objets à identité.
 *
 *  @param base    la fiche telle qu'elle était à la dernière lecture.
 *  @param locale  ce qu'il y a à l'écran maintenant.
 *  @param serveur ce que la relecture rapporte, déjà passée par
 *                 `reprendreDonnees`.
 */
export function rebaserDonnees(
  base: DonneesSociete, locale: DonneesSociete, serveur: DonneesSociete,
): DonneesSociete {
  const fusion = { ...serveur } as Record<string, unknown>;
  const brute = locale as unknown as Record<string, unknown>;
  const avant = base as unknown as Record<string, unknown>;
  for (const cle of Object.keys(brute)) {
    if (JSON.stringify(brute[cle]) !== JSON.stringify(avant[cle])) {
      fusion[cle] = brute[cle];
    }
  }
  return fusion as unknown as DonneesSociete;
}

/** L'ANCIENNE LIGNE UNIQUE, remontée dans le tableau.
 *
 *  Une fiche remplie avant le tableau porte `objectifPrincipal`,
 *  `horizonPlacement` et `montantEnvisage` à plat : c'était l'objectif n° 1
 *  retenu, son horizon et son montant, soit exactement une ligne du
 *  tableau. Elle y monte telle quelle, et seulement si le tableau est vide :
 *  une fiche corrigée depuis a la sienne, et la recopier ferait un doublon
 *  à chaque ouverture. */
function objectifsRepris(stockees: Partial<DonneesSociete>): LigneObjectif[] {
  const lignes = reprendreObjectifs(stockees.objectifsOperation);
  if (lignes.length > 0) return lignes;
  const ancienne = stockees as Record<string, unknown>;
  const libelle = String(ancienne.objectifPrincipal ?? "").trim();
  const horizon = String(ancienne.horizonPlacement ?? "").trim();
  const montant = String(ancienne.montantEnvisage ?? "").trim();
  if (libelle) return [{ id: "legacy:0", libelle, horizon, montant }];
  /* LES ANCIENNES CASES ET L'« AUTRE », remontés à leur tour : une fiche
     cochée à l'époque porte `objectifsContrat` (les cases) et
     `objectifAutre` (le champ libre) sans qu'aucun tableau n'existe. Chacun monte en une
     ligne, sans horizon ni montant : les cases n'en portaient pas. */
  const cases = Array.isArray(ancienne.objectifsContrat)
    ? (ancienne.objectifsContrat as unknown[]).map((c) => String(c).trim()).filter((c) => c !== "")
    : [];
  const autre = String(ancienne.objectifAutre ?? "").trim();
  const reprises = cases.map((c, rang) => ({
    id: `legacy:${rang}`, libelle: c, horizon: "", montant: "",
  }));
  if (autre) {
    reprises.push({ id: `legacy:${reprises.length}`, libelle: autre, horizon: "", montant: "" });
  }
  return reprises;
}

/** Qui a le droit de signer pour la société.
 *
 *  BORNÉ au dirigeant et aux bénéficiaires effectifs : désigner quelqu'un
 *  d'étranger à la fiche produirait un bulletin assureur faux, et personne
 *  ne le verrait avant la signature. Le serveur tient la même règle (409
 *  `signataire_invalide`) : l'écran ne fait que ne pas la proposer.
 *
 *  Le dirigeant vient EN TÊTE et n'apparaît qu'une fois, même s'il est
 *  aussi bénéficiaire effectif : deux lignes pour la même personne feraient
 *  croire à deux rôles distincts.
 *
 *  ET SEULEMENT DES PERSONNES PHYSIQUES (une société ne tient pas un
 *  stylo). Une holding se rattache comme bénéficiaire effectif : la proposer ferait
 *  partir l'enveloppe sans personne
 *  pour signer. Le serveur la refuse aussi (409 `signataire_invalide`). */
export type OptionSignataire = {
  personneId: string;
  libelle: string;
  role: string;
};

export function optionsSignataire(
  dirigeant: { id: string; nom: string; prenom?: string | null } | undefined,
  beneficiaires: {
    personne_id: string; nom: string; prenom: string | null; nature?: string;
  }[],
): OptionSignataire[] {
  const options: OptionSignataire[] = [];
  if (dirigeant) {
    options.push({
      personneId: dirigeant.id,
      libelle: nomComplet(dirigeant.prenom ?? null, dirigeant.nom),
      role: "Dirigeant",
    });
  }
  for (const b of beneficiaires) {
    if (b.nature === "morale") continue;
    if (options.some((o) => o.personneId === b.personne_id)) continue;
    options.push({
      personneId: b.personne_id,
      libelle: nomComplet(b.prenom, b.nom),
      role: "Bénéficiaire effectif",
    });
  }
  return options;
}
