/**
 * Champs du bilan patrimonial vus depuis les deux sources de propositions :
 * celles d'un rendez-vous (clé FicheData en dot-path : « personne1.profession »,
 * « impotRevenu », « q1Risque ») et celles des pièces déposées (colonne de
 * `personne` en snake_case : « nom », « date_naissance », « code_postal »). Ce
 * module donne le libellé français d'affichage et la section du bilan où le champ
 * se corrige (celle où le bandeau de propositions doit le montrer).
 *
 * La table suit les REGISTRES du back : seuls les champs qu'il peut réellement
 * proposer y figurent. Repli assumé : un champ inconnu s'affiche par sa clé brute
 * et n'a pas de section (il n'apparaît dans aucun bandeau) ; le jour où le back
 * étend un registre, on l'ajoute ici, rien ne casse en attendant.
 *
 * Les deux espaces de nommage ne se recouvrent pas (camelCase contre
 * snake_case), sauf `adresse` et `ville` : même champ, même libellé, même
 * section, la table sert les deux d'une seule entrée.
 */

import { montantGroupe } from "@/lib/formats";

/** Les sections du bilan qui portent un bandeau de propositions. */
export type SectionBilan =
  | "etat-civil"
  | "patrimoine"
  /* La clé garde son nom : elle voyage dans les propositions déjà posées. Elle
     désigne l'étiquette « Revenus ». */
  | "revenus-charges"
  | "charges"
  | "fiscalite"
  | "objectifs"
  | "questionnaires"
  /* Les onglets de la fiche SOCIÉTÉ. Une proposition sur une société se
     range dans ses blocs à elle : une
     proposition s'arbitre là où le champ se corrige, et sur une morale ce
     n'est ni l'état civil ni la fiscalité d'un foyer. Mêmes identifiants
     que `lib/sections-societe`, pour que le bandeau se monte sans table de
     correspondance. */
  | "societe-identite"
  | "societe-bilan"
  | "societe-actifs"
  | "societe-passifs"
  | "societe-objectifs"
  | "societe-beneficiaires";

/** Nom de chaque section, pour les écrans qui RENVOIENT vers elle (le
 *  compteur de propositions de la section des pièces). Repris du menu de la
 *  fiche, abrégé : « État civil & Famille » s'y lit « État civil ». */
export const LIBELLES_SECTION_BILAN: Record<SectionBilan, string> = {
  "etat-civil": "État civil",
  patrimoine: "Patrimoine",
  "revenus-charges": "Revenus",
  charges: "Charges",
  fiscalite: "Fiscalité",
  objectifs: "Objectifs",
  questionnaires: "Questionnaires",
  "societe-identite": "Identité & fiscalité",
  "societe-bilan": "Bilan entreprise",
  "societe-actifs": "Actifs",
  "societe-passifs": "Passifs",
  "societe-objectifs": "Objectifs de l'opération",
  "societe-beneficiaires": "Parties prenantes",
};


/* Sous-champs de personne1 / personne2 (PersonneData). Le revenu annuel et
   la situation professionnelle se saisissent dans l'état civil (carte
   PersonneForm) : ils suivent leur racine. */
const LIBELLES_PERSONNE: Record<string, string> = {
  civilite: "Civilité",
  nom: "Nom",
  nomNaissance: "Nom de naissance",
  prenom: "Prénom",
  /* Les deuxième et troisième prénoms de l'état civil. La lecture d'une
     pièce d'identité les propose à part du prénom d'usage, qui reste seul sur
     `personne.prenom`. */
  autresPrenoms: "Autres prénoms",
  dateNaissance: "Date de naissance",
  lieuNaissance: "Lieu de naissance",
  /* Les deux cases que la BANDE d'une pièce d'identité renseigne. Sans
     elles ici, leur proposition s'afficherait « personne1.numPiece », le
     dot-path brut, faute de libellé. Libellés
     plus longs que ceux de la fiche (« Pièce d'identité », « N° pièce ») : dans
     un bandeau de propositions, le champ se lit hors du formulaire qui le
     contextualise. */
  pieceIdentite: "Type de pièce d'identité",
  numPiece: "Numéro de la pièce d'identité",
  nationalite: "Nationalité",
  /* Les deux faits qui font sortir le LCB-FT : saisis
     dans l'état civil, jamais redemandés dans le contrôle. */
  residenceFiscale: "Résidence fiscale",
  ppe: "Personne politiquement exposée",
  telephone: "Téléphone",
  email: "Email",
  statutPro: "Statut professionnel",
  profession: "Profession",
  employeur: "Employeur",
  secteurActivite: "Secteur d'activité",
  revenuAnnuel: "Revenu annuel brut",
  /* Procédure IAS : le bilan vaut KYC. */
  niveauEtudes: "Niveau d'études",
  assurancesDetenues: "Contrats d'assurance détenus",
};

const LIBELLES_QUESTIONNAIRE: Record<string, string> = {
  Risque: "Tolérance au risque",
  Connaissances: "Connaissances financières",
  PerteMax: "Perte maximale acceptable",
  ExpAssuranceVie: "Expérience assurance-vie",
  ExpPEA: "Expérience PEA / compte-titres",
  ExpImmobilier: "Expérience immobilier d'investissement",
  ExpStructures: "Expérience produits structurés",
  ExpPE: "Expérience private equity",
};

const LIBELLES_CHAMP: Record<string, string> = {
  situationMatrimoniale: "Situation matrimoniale",
  regimeMatrimonial: "Régime matrimonial",
  personnesACharge: "Personnes à charge",
  adresse: "Adresse",
  codePostal: "Code postal",
  ville: "Ville",
  residencePrincipaleLocataire: "Locataire de la résidence principale",
  loyerRP: "Loyer de la résidence principale",
  liquidites: "Liquidités / comptes courants",
  /* Le patrimoine professionnel est une LISTE. Le Kbis propose une ligne
     de société entière, jamais deux champs plats.
     Les trois noms plats RESTENT ici : une ancienne proposition peut être
     encore en attente chez un conseiller, elle doit s'afficher
     avec son libellé jusqu'à ce qu'il la tranche. `detientSociete`, lui,
     a quitté les deux registres du back : la liste dit ce que la case
     disait. */
  societes: "Société",
  nomSociete: "Nom de la société",
  formeSociete: "Forme juridique de la société",
  valorisationSociete: "Valorisation de la société",
  impotRevenu: "Impôt sur le revenu",
  taxeFonciere: "Taxe foncière",
  chargesEmprunt: "Charges d'emprunt",
  loyerCharges: "Loyer / charges d'habitation",
  pensionsAlimentaires: "Pensions alimentaires",
  autresCharges: "Autres charges",
  /* La charge dictée au rendez-vous est une LIGNE de
     `autresChargesLignes` ; la proposition porte cette clé. */
  autresChargesLignes: "Autre charge",
  tmi: "TMI",
  revenuFiscalReference: "Revenu fiscal de référence",
  nbParts: "Nombre de parts fiscales",
  /* Cibles de l'avis d'imposition. */
  nbPartsSaisi: "Nombre de parts",
  revenuImposable: "Revenu imposable",
  ifi: "Assujetti à l'IFI",
  ifiMontant: "Montant IFI",
  dispositifsFiscaux: "Dispositifs fiscaux",
  /* Les libellés de l'étiquette ; les précisions sont son commentaire. */
  objectifs: "Objectifs du client",
  objectifsPrecisions: "Commentaire sur les objectifs",
  horizonPlacement: "Horizon de placement",
  /* Les trois champs de l'ancienne carte ESG. Le back ne les PROPOSE plus
     (le questionnaire de durabilité pose la question au client).
     Ils restent ici quand même : d'anciennes propositions
     peuvent encore attendre dans un bandeau, et les retirer de la table
     les ferait disparaître de l'écran en silence (un champ inconnu n'a
     pas de section, donc aucun bandeau) au lieu de laisser le conseiller
     les traiter. Elles se videront d'elles-mêmes. */
  esgImportance: "Importance des critères ESG",
  esgExclusions: "Secteurs exclus (ESG)",
  esgPrecisions: "Précisions ESG",
  /* Colonnes de `personne` lues sur les pièces. `adresse` et
     `ville` sont déjà au-dessus (mêmes noms côté FicheData). Les deux
     dates d'information (expiration de la pièce d'identité, date du
     justificatif) ne s'écrivent nulle part : elles renseignent le CGP sur
     la fraîcheur du document. */
  nom: "Nom",
  prenom: "Prénom",
  date_naissance: "Date de naissance",
  date_expiration: "Expiration de la pièce",
  code_postal: "Code postal",
  date_document: "Date du document",
  /* Les champs d'INFORMATION des pièces lues : ils n'écrivent nulle part,
     le conseiller les lit et marque vu. Sans libellé, ils s'afficheraient
     en clé brute dans le bandeau. Un champ que le back propose a son
     libellé ici, sans exception. */
  situation_familiale: "Situation familiale (avis)",
  annee_revenus: "Année des revenus",
  date_etablissement: "Date d'établissement de l'avis",
  revenu_brut_global: "Revenu brut global (avis)",
  siret_employeur: "SIRET de l'employeur",
  periode: "Période du bulletin",
  salaire_brut_du_mois: "Salaire brut du mois",
  net_a_payer_du_mois: "Net à payer du mois",
  net_imposable_cumul_annuel: "Net imposable cumulé sur l'année",
  /* Hors bulletin de décembre, le cumul est PARTIEL : il ne vise plus le
     revenu annuel, et son nom doit le dire au conseiller qui le lit. */
  net_imposable_cumul_a_la_periode: "Net imposable cumulé à la date du bulletin",
};
for (const [suffixe, libelle] of Object.entries(LIBELLES_QUESTIONNAIRE)) {
  LIBELLES_CHAMP[`q1${suffixe}`] = `${libelle} (personne 1)`;
  LIBELLES_CHAMP[`q2${suffixe}`] = `${libelle} (personne 2)`;
}

const SECTION_PAR_RACINE: Record<string, SectionBilan> = {
  personne1: "etat-civil",
  personne2: "etat-civil",
  situationMatrimoniale: "etat-civil",
  regimeMatrimonial: "etat-civil",
  personnesACharge: "etat-civil",
  adresse: "etat-civil",
  codePostal: "etat-civil",
  ville: "etat-civil",
  residencePrincipaleLocataire: "patrimoine",
  loyerRP: "patrimoine",
  liquidites: "patrimoine",
  societes: "patrimoine",
  nomSociete: "patrimoine",
  formeSociete: "patrimoine",
  valorisationSociete: "patrimoine",
  impotRevenu: "fiscalite",
  taxeFonciere: "charges",
  chargesEmprunt: "charges",
  loyerCharges: "charges",
  pensionsAlimentaires: "charges",
  autresCharges: "charges",
  autresChargesLignes: "charges",
  tmi: "fiscalite",
  revenuFiscalReference: "fiscalite",
  nbParts: "fiscalite",
  nbPartsSaisi: "fiscalite",
  revenuImposable: "fiscalite",
  ifi: "fiscalite",
  ifiMontant: "fiscalite",
  dispositifsFiscaux: "fiscalite",
  objectifs: "objectifs",
  objectifsPrecisions: "objectifs",
  /* `horizonPlacement` n'est plus PROPOSÉ (l'horizon vit par ligne
     d'objectif, l'onglet n'a plus de case unique où le corriger). Il reste
     routé et nommé quand même, même doctrine que les champs ESG ci-dessus :
     une ancienne proposition attend
     peut-être dans un bandeau, et la retirer de la table l'y ferait
     disparaître en silence au lieu de laisser le conseiller l'écarter. */
  horizonPlacement: "objectifs",
  esgImportance: "questionnaires",
  esgExclusions: "questionnaires",
  esgPrecisions: "questionnaires",
  /* Identité et domicile se corrigent dans l'état civil, y
     compris les deux dates d'information, qui parlent de la pièce d'où
     sort l'identité. */
  nom: "etat-civil",
  prenom: "etat-civil",
  date_naissance: "etat-civil",
  date_expiration: "etat-civil",
  code_postal: "etat-civil",
  date_document: "etat-civil",
  /* Les champs d'INFORMATION des pièces lues, rangés là où on les LIT.
     Sans entrée ici, ils
     retombaient tous sur le repli de `sectionProposition`, l'état civil :
     un SIRET d'employeur et un salaire brut du mois s'y empilaient sous
     « Nom » et « Date de naissance », et le conseiller lisait 24
     propositions dans la section où il en attendait six. */
  siret_employeur: "revenus-charges",
  periode: "revenus-charges",
  salaire_brut_du_mois: "revenus-charges",
  net_a_payer_du_mois: "revenus-charges",
  net_imposable_cumul_annuel: "revenus-charges",
  net_imposable_cumul_a_la_periode: "revenus-charges",
  revenu_brut_global: "fiscalite",
  annee_revenus: "fiscalite",
  date_etablissement: "fiscalite",
  situation_familiale: "etat-civil",
};
for (const suffixe of Object.keys(LIBELLES_QUESTIONNAIRE)) {
  SECTION_PAR_RACINE[`q1${suffixe}`] = "questionnaires";
  SECTION_PAR_RACINE[`q2${suffixe}`] = "questionnaires";
}

/* Les champs de la fiche SOCIÉTÉ, et l'onglet où chacun
   se corrige. Table SÉPARÉE et non des entrées de plus dans la précédente :
   une même clé peut exister des DEUX côtés sans désigner le même écran, et
   fusionner les deux tables ferait gagner l'une au détriment de l'autre, en
   silence. */
/** Le `champ` que porte une proposition de bénéficiaire effectif.
 *
 *  Ce n'est PAS un chemin dans le bilan : rien ne s'y écrit, et c'est la
 *  charge structurée de la proposition qui porte de quoi créer la personne
 *  à la confirmation. Même chaîne que `application.CHAMP_BENEFICIAIRE`
 *  côté serveur. */
export const CHAMP_BENEFICIAIRE = "beneficiairesEffectifs";

const SECTION_PAR_CHAMP_SOCIETE: Record<string, SectionBilan> = {
  codeApe: "societe-identite",
  effectif: "societe-identite",
  telephone: "societe-identite",
  email: "societe-identite",
  objetSocial: "societe-identite",
  objetPlacementPresent: "societe-identite",
  qualiteRepresentant: "societe-identite",
  pouvoirsSuffisants: "societe-identite",
  regimeFiscal: "societe-identite",
  impositionAssocies: "societe-identite",
  tresorerieTotale: "societe-actifs",
  excedentAReorienter: "societe-actifs",
  horizonExcedent: "societe-actifs",
  totalDettes: "societe-passifs",
  commentaireDettes: "societe-passifs",
  /* `objectifsContrat` n'est plus SAISI (la liste à cocher faisait doublon
     avec le tableau des objectifs).
     Il reste routé et nommé quand même, même doctrine que `horizonPlacement`
     ci-dessus : une ancienne proposition attend peut-être dans
     un bandeau, et la retirer de la table l'y ferait disparaître en
     silence au lieu de laisser le conseiller l'écarter. */
  objectifsContrat: "societe-objectifs",
  motsDuClient: "societe-objectifs",
  /* Une proposition de bénéficiaire effectif ne vise AUCUN champ du JSONB :
     elle porte une personne à créer, et c'est l'onglet où on la crée à la
     main qui la reçoit. */
  [CHAMP_BENEFICIAIRE]: "societe-beneficiaires",
};

const LIBELLES_CHAMP_SOCIETE: Record<string, string> = {
  codeApe: "Code APE",
  effectif: "Effectif",
  telephone: "Téléphone de la société",
  email: "Email de la société",
  objetSocial: "Nature de l'activité ou objet social",
  objetPlacementPresent: "Statuts : objet « placement » présent ?",
  qualiteRepresentant: "Agissant en qualité de",
  pouvoirsSuffisants: "Pouvoirs statutaires suffisants ?",
  regimeFiscal: "Régime fiscal et nature de la PM",
  impositionAssocies: "Imposition des associés",
  tresorerieTotale: "Trésorerie totale",
  excedentAReorienter: "Excédent à réorienter",
  horizonExcedent: "Horizon de disponibilité de l'excédent",
  totalDettes: "Total dettes financières",
  commentaireDettes: "Commentaire sur les dettes",
  objectifsContrat: "Objectifs poursuivis par le contrat",
  motsDuClient: "Dans les mots du client",
  [CHAMP_BENEFICIAIRE]: "Bénéficiaire effectif entendu",
};

/* Montants de la fiche société : même règle d'affichage groupé. */
const MONTANTS_SOCIETE = new Set([
  "tresorerieTotale",
  "excedentAReorienter",
  "totalDettes",
]);

/** Libellé français d'un champ en dot-path ; repli = la clé brute. */
export function libelleChampBilan(champ: string, morale = false): string {
  if (morale) {
    const societe = LIBELLES_CHAMP_SOCIETE[champ];
    if (societe) return societe;
  }
  const direct = LIBELLES_CHAMP[champ];
  if (direct) return direct;
  const [racine, ...reste] = champ.split(".");
  if ((racine === "personne1" || racine === "personne2") && reste.length === 1) {
    const sous = LIBELLES_PERSONNE[reste[0]];
    if (sous) return `${sous} (personne ${racine === "personne1" ? "1" : "2"})`;
  }
  return champ;
}

/** Section du bilan où le champ se corrige (décidée par la racine du
 *  dot-path) ; null pour un champ inconnu, qui n'entre dans aucun bandeau. */
export function sectionDuChampBilan(
  champ: string,
  /** La fiche regardée est-elle une personne MORALE ? Sa table passe alors
   *  en premier : une même clé peut exister des deux côtés sans désigner le
   *  même onglet. */
  morale = false,
): SectionBilan | null {
  if (morale) {
    const societe = SECTION_PAR_CHAMP_SOCIETE[champ];
    if (societe) return societe;
  }
  // Le revenu annuel est un champ de la personne, mais il se corrige là où
  // le conseiller lit les revenus : la section Revenus, pas l'état civil.
  if (CHAMPS_DES_REVENUS.has(champ)) return "revenus-charges";
  return SECTION_PAR_RACINE[champ.split(".")[0]] ?? null;
}

const CHAMPS_DES_REVENUS = new Set(["personne1.revenuAnnuel", "personne2.revenuAnnuel"]);

/* Champs booléens de FicheData proposables par l'analyse : leurs valeurs
   arrivent en chaînes "true"/"false". */
const CHAMPS_BOOLEENS = new Set(["residencePrincipaleLocataire", "ifi"]);
for (const suffixe of Object.keys(LIBELLES_QUESTIONNAIRE)) {
  if (suffixe.startsWith("Exp")) {
    CHAMPS_BOOLEENS.add(`q1${suffixe}`);
    CHAMPS_BOOLEENS.add(`q2${suffixe}`);
  }
}

/* Champs MONTANT du registre : leur valeur se lit groupée par milliers, comme
   la case où le conseiller ira la corriger. La liste est
   explicite et ne se devine pas : un numéro de téléphone et un code postal
   sont des suites de chiffres qu'un groupement rendrait illisibles. */
const CHAMPS_MONTANTS = new Set([
  "personne1.revenuAnnuel",
  "personne2.revenuAnnuel",
  "loyerRP",
  "liquidites",
  "valorisationSociete",
  "impotRevenu",
  "taxeFonciere",
  "chargesEmprunt",
  "loyerCharges",
  "pensionsAlimentaires",
  "autresCharges",
  "autresChargesLignes",
  "revenuFiscalReference",
  "revenuImposable",
  "ifiMontant",
]);

/** Valeur d'une proposition telle qu'elle s'affiche : un booléen servi en
 *  "true"/"false" se lit Oui/Non, un montant se lit groupé par milliers, tout
 *  le reste passe verbatim. */
export function valeurLisible(
  champ: string, valeur: string, morale = false,
): string {
  if (morale && MONTANTS_SOCIETE.has(champ)) return montantGroupe(valeur);
  if (CHAMPS_MONTANTS.has(champ)) return montantGroupe(valeur);
  if (!CHAMPS_BOOLEENS.has(champ)) return valeur;
  if (valeur === "true") return "Oui";
  if (valeur === "false") return "Non";
  return valeur;
}

/* Repli assumé, différent des rendez-vous : une proposition dont le front
   ne connaît pas encore le champ tombe dans l'état civil (les pièces
   d'identité y écrivent toutes), affichée en clé brute. Le back, lui, sait écrire la colonne : la
   cacher ferait perdre la valeur sans que personne ne le voie.
   Exportée : le compteur de la section des pièces range les propositions
   par la MÊME règle, sinon il annoncerait une section vide. */
export function sectionProposition(champ: string): SectionBilan {
  return sectionDuChampBilan(champ) ?? "etat-civil";
}
