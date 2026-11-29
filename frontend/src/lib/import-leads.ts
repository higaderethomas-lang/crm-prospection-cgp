/**
 * Parsing des fichiers d'import de leads (le parsing vit au front, l'API reçoit
 * des lignes propres).
 *
 * Deux entrées : un fichier (.xlsx, .xls, .csv) ou du texte collé.
 * Une sortie : des lignes {nom, prenom, telephone, email} prêtes pour
 * POST /leads/import.
 *
 * La détection de colonnes se fait par en-têtes (français, anglais, exports
 * d'outils d'enrichissement), avec repli sur le contenu (regex téléphone/email)
 * puis sur les positions fixes du comportement livré
 * (Nom;Prénom;Téléphone;Email).
 */
import * as XLSX from "xlsx";
import type { ImporterLeadsLigne } from "./api-types";
import { dateNaissanceIso } from "./date-locale";

interface ColonnesDetectees {
  nom: string;
  prenom: string | null;
  telephone: string;
  email: string | null;
  titre_poste: string | null;
  entreprise: string | null;
  linkedin_url: string | null;
  photo_url: string | null;
  /** Colonne optionnelle des anniversaires. */
  date_naissance: string | null;
  /** La civilité du fichier, gardée. */
  civilite: string | null;
}

/** Une ligne non vide qui n'entrera pas, et pourquoi (aucune ligne ne
 *  disparaît sans un mot). */
export interface LigneEcartee {
  motif: "sans nom" | "sans téléphone ni email valide";
  /** Les cellules non vides de la ligne, pour que le conseiller la
   *  reconnaisse : un numéro de ligne mentirait dès que le fichier porte
   *  des lignes vides, que la lecture saute. */
  extrait: string;
}

export interface AnalyseImport {
  lignes: ImporterLeadsLigne[];
  /** En-têtes retenues ; null = repli positionnel (Nom;Prénom;Téléphone;Email). */
  colonnes: ColonnesDetectees | null;
  /** Lignes non vides écartées faute de nom ou de moyen de contact. */
  nbIgnorees: number;
  /** Les mêmes, nommées. */
  ecartees: LigneEcartee[];
  /** Lignes gardées dont l'email a été vidé parce qu'il n'en était pas un
   *  (le téléphone les rend joignables). */
  nbEmailsVides: number;
}

/* ------------------------------------------------------------------ */
/* Lecture                                                             */
/* ------------------------------------------------------------------ */

/** Le fichier n'est pas ce que son extension annonce : un .xlsx est une
 *  archive ZIP, un texte renommé n'en est pas une (SheetJS le lirait comme
 *  un CSV et l'écran parlerait de colonnes manquantes au lieu de dire que le
 *  fichier est illisible). */
export class FichierIllisible extends Error {}

/** Lit un fichier en matrice de cellules. Les .xlsx/.xls passent par SheetJS. */
export async function lireFichierLeads(file: File): Promise<string[][]> {
  const tampon = new Uint8Array(await lireOctets(file));
  if (/\.xlsx$/i.test(file.name) && !estArchiveZip(tampon)) {
    throw new FichierIllisible(file.name);
  }
  if (/\.xlsx?$/i.test(file.name)) {
    return matriceDepuisClasseur(XLSX.read(tampon, { type: "array" }));
  }
  return matriceDepuisTexte(decoderTexte(tampon));
}

/** `Blob.arrayBuffer` manque à certains environnements (jsdom) : la lecture
 *  par `FileReader` est la plus ancienne et la plus partagée. */
function lireOctets(file: Blob): Promise<ArrayBuffer> {
  if (typeof file.arrayBuffer === "function") return file.arrayBuffer();
  return new Promise((resoudre, rejeter) => {
    const lecteur = new FileReader();
    lecteur.onload = () => resoudre(lecteur.result as ArrayBuffer);
    lecteur.onerror = () => rejeter(lecteur.error);
    lecteur.readAsArrayBuffer(file);
  });
}

const estArchiveZip = (octets: Uint8Array) =>
  octets[0] === 0x50 && octets[1] === 0x4b;

/**
 * UTF-8 d'abord, Windows-1252 si ce n'en est pas. « CSV (séparateur :
 * point-virgule) » d'Excel sous Windows écrit en Windows-1252 : décodé en UTF-8,
 * « Prénom » devenait « Pr�nom », l'en-tête n'était plus reconnu et les prénoms
 * partaient sans un mot ; « Lefèvre » s'importait « Lef�vre ». Un octet invalide
 * en UTF-8 suffit à trancher : un vrai fichier UTF-8 n'en porte aucun. La marque
 * d'ordre (BOM) est ôtée par le décodeur UTF-8.
 */
export function decoderTexte(octets: Uint8Array): string {
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(octets);
  } catch {
    return new TextDecoder("windows-1252").decode(octets);
  }
}

function matriceDepuisClasseur(classeur: XLSX.WorkBook): string[][] {
  for (const nomFeuille of classeur.SheetNames) {
    const matrice = XLSX.utils.sheet_to_json<string[]>(classeur.Sheets[nomFeuille], {
      header: 1, defval: "", raw: false,
    }).map(l => l.map(c => String(c ?? "").trim()));
    if (matrice.some(l => l.some(c => c !== ""))) return matrice;
  }
  return [];
}

/**
 * Découpe d'un CSV ou d'un texte collé, GUILLEMETS COMPRIS (RFC 4180).
 *
 * Une découpe ligne par ligne puis `split(sep)`, sans regarder les guillemets, ne
 * suffit pas. Un champ cité qui contient le séparateur (« Lille, Nord,
 * Hauts-de-France, France ») se cassait en quatre cellules et DÉCALAIT toute la
 * fin de la ligne : la colonne société atterrissait sous « Téléphone », d'où des
 * numéros valant un nom de société.
 *
 * Un champ cité peut aussi contenir des RETOURS À LA LIGNE (les descriptions
 * d'entreprise en ont) : découper d'abord sur les sauts de ligne coupait un
 * enregistrement en plusieurs (un export de 200 contacts peut compter 1823
 * lignes).
 *
 * D'où un balayage caractère par caractère : c'est la seule façon de savoir
 * si un séparateur ou un saut de ligne est une frontière ou du texte.
 */
export function matriceDepuisTexte(texte: string): string[][] {
  if (texte.trim() === "") return [];
  const sep = separateurDominant(texte);
  const matrice: string[][] = [];
  let ligne: string[] = [];
  let cellule = "";
  let cite = false;
  // `\r` ignoré hors citation : un fichier Windows finirait sinon chaque
  // dernière cellule par un caractère invisible, et « phone\r » ne
  // ressemblerait plus à « phone ».
  const brut = texte.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const finDeLigne = () => {
    ligne.push(cellule.trim());
    cellule = "";
    // Une ligne vide n'est pas un enregistrement : elle ne doit pas
    // devenir un contact sans nom, ni fausser le compte des ignorées.
    if (ligne.some(c => c !== "")) matrice.push(ligne);
    ligne = [];
  };
  for (let i = 0; i < brut.length; i++) {
    const c = brut[i];
    if (cite) {
      // Deux guillemets DANS un champ cité valent un guillemet littéral.
      if (c === '"' && brut[i + 1] === '"') { cellule += '"'; i++; continue; }
      if (c === '"') { cite = false; continue; }
      cellule += c;
      continue;
    }
    if (c === '"' && cellule.trim() === "") { cite = true; cellule = ""; continue; }
    if (c === sep) { ligne.push(cellule.trim()); cellule = ""; continue; }
    if (c === "\n") { finDeLigne(); continue; }
    cellule += c;
  }
  if (cellule !== "" || ligne.length > 0) finDeLigne();
  return matrice;
}

/**
 * Le séparateur du fichier, mesuré sur le PREMIER ENREGISTREMENT et hors
 * citation : compter sur le texte entier ferait gagner la virgule dès qu'une
 * description en contient plus que l'en-tête n'a de points-virgules.
 */
function separateurDominant(texte: string): string {
  const compte = (sep: string) => {
    let n = 0;
    let cite = false;
    for (let i = 0; i < texte.length; i++) {
      const c = texte[i];
      if (c === '"') {
        if (cite && texte[i + 1] === '"') { i++; continue; }
        cite = !cite;
        continue;
      }
      if (cite) continue;
      if (c === "\n" || c === "\r") break;
      if (c === sep) n++;
    }
    return n;
  };
  const meilleur = [";", "\t", ","]
    .map(s => ({ s, n: compte(s) }))
    .sort((a, b) => b.n - a.n)[0];
  return meilleur.n > 0 ? meilleur.s : ";";
}

/* ------------------------------------------------------------------ */
/* Détection des colonnes                                              */
/* ------------------------------------------------------------------ */

const normaliser = (s: string) =>
  s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[\s_-]+/g, " ").trim();

/**
 * Les DEUX lectures d'un en-tête, et il en faut deux.
 *
 * Couper le camelCase sert aux exports d'outils de prospection : leurs en-têtes
 * s'écrivent `jobTitle`, `linkedinUrl`, `companyName`. Sans la coupure,
 * « jobtitle » ne ressemble à aucun candidat et trois colonnes utiles restent sur
 * le carreau.
 *
 * Mais couper TOUJOURS casse les mots qui portent une capitale interne :
 * « LinkedIn » devient « linked in » et ne se reconnaît plus. On garde donc
 * les deux formes et on accepte qu'une seule corresponde. Une règle de deux
 * lignes qui couvre les deux familles d'export, là où une reconnaissance au
 * jugé se tromperait un jour sur une colonne, sans qu'on sache laquelle.
 */
const formesEntete = (s: string): string[] => {
  const brute = normaliser(s);
  const coupee = normaliser(s.replace(/([a-z0-9])([A-Z])/g, "$1 $2"));
  return coupee === brute ? [brute] : [brute, coupee];
};

/** Candidats par champ, du plus fort au plus faible (match exact prioritaire). */
const CANDIDATS: Record<keyof ColonnesDetectees, string[]> = {
  nom: ["dirigeant nom", "nom", "last name", "lastname", "nom de famille", "surname", "family name"],
  prenom: ["dirigeant prenom", "prenom", "first name", "firstname", "given name"],
  telephone: ["telephone", "tel", "phone number", "phone", "mobile", "portable", "numero de telephone", "numero"],
  email: ["email", "e mail", "mail", "courriel", "adresse email"],
  // "title" nu (export d'enrichissement) avant "job title" ; pas de "titre" seul
  // (civilité). « profession » et « métier » : un fichier de salon les nomme
  // ainsi.
  titre_poste: [
    "poste", "fonction", "title", "job title", "intitule de poste", "profession",
    "metier", "qualite",
  ],
  // Pas de "company" nu : en préfixe il volerait "Company LinkedIn Url" etc.
  entreprise: ["entreprise", "societe", "companyname", "company name", "raison sociale"],
  // Jamais "profileurl" : dans un export d'enrichissement c'est une URL interne
  // Sales Navigator.
  linkedin_url: ["linkedin url", "url linkedin", "linkedin profile url", "linkedin", "lien linkedin"],
  // « profile image url » grâce à la coupure du camelCase : un export
  // d'enrichissement écrit `profileImageUrl`, qui se lit en trois mots. La forme
  // collée reste listée, un export tout en bas de casse existe.
  photo_url: [
    "profile image url", "profileimageurl", "photo url", "url photo",
    "photo de profil", "avatar", "photo",
  ],
  // "naissance" nu en dernier : "Nom de naissance" ne matche pas (ni exact ni
  // préfixe), seule une colonne réellement nommée ainsi est prise.
  date_naissance: ["date de naissance", "birthday", "birth date", "birthdate", "date of birth", "dob", "naissance"],
  civilite: ["civilite", "civ", "salutation"],
};

/** La civilité au vocabulaire de la fiche (« M. » / « Mme ») ; ce qui
 *  ne se reconnaît pas reste vide plutôt que deviné. */
function civiliteDe(valeur: string): "M." | "Mme" | undefined {
  const v = normaliser(valeur).replace(/\./g, "");
  if (["m", "mr", "monsieur"].includes(v)) return "M.";
  if (["mme", "madame", "mlle", "mademoiselle", "mrs", "ms"].includes(v)) return "Mme";
  return undefined;
}

/**
 * LE NUMÉRO À UN SEUL FORMAT : `0611223302`, `06.11.22.33.04` et `+33 6 11 22 33
 * 03` ne doivent pas se côtoyer dans la liste. Un numéro français se range par
 * paires, l'indicatif gardé s'il est écrit (un conseiller à Dubaï compose le +33) ;
 * tout autre numéro reste tel qu'il est écrit.
 */
function telephoneLisible(valeur: string): string {
  const compact = valeur.replace(/[\s.()/-]/g, "");
  const paires = (chiffres: string) => chiffres.replace(/(\d{2})(?=\d)/g, "$1 ");
  if (/^0[1-9]\d{8}$/.test(compact)) return paires(compact);
  const international = compact.match(/^(?:\+33|0033)([1-9])(\d{8})$/);
  if (international) return `+33 ${international[1]} ${paires(international[2])}`;
  return valeur;
}

const CANDIDATS_NOM_COMPLET = ["full name", "fullname", "nom complet", "name", "contact"];

/**
 * Meilleure colonne pour une liste de candidats : match exact d'abord (dans
 * l'ordre des candidats), puis en-tête qui commence par le candidat (les
 * variantes suffixées type "Phone number (source)" restent éligibles, derrière
 * les colonnes nues comme "First Name").
 *
 * À ÉGALITÉ DE NOM, LA COLONNE QUI PORTE DES VALEURS GAGNE. Un même export peut
 * nommer deux fois la même chose - « lastName » à côté de « Last Name » - et n'en
 * remplir qu'une. Prendre la première venue rendait un fichier entier vide alors
 * que la donnée était là, deux colonnes plus loin.
 */
function chercherColonne(
  entetes: string[], candidats: string[], donnees: string[][] = [],
): number {
  const formes = entetes.map(formesEntete);
  const porteDesValeurs = (colonne: number) =>
    donnees.some(l => (l[colonne] ?? "").trim() !== "");
  const meilleure = (indices: number[]) => {
    if (indices.length === 0) return -1;
    // Toutes vides : la première, elle ne vaut pas moins qu'une autre.
    return indices.find(porteDesValeurs) ?? indices[0];
  };
  for (const candidat of candidats) {
    const exacts = formes.flatMap((f, i) => (f.includes(candidat) ? [i] : []));
    const choisie = meilleure(exacts);
    if (choisie !== -1) return choisie;
  }
  for (const candidat of candidats) {
    const prefixes = formes.flatMap((f, i) =>
      f.some(e => e.startsWith(candidat + " ") || e.startsWith(candidat + "("))
        ? [i] : [],
    );
    const choisie = meilleure(prefixes);
    if (choisie !== -1) return choisie;
  }
  return -1;
}

const RE_TELEPHONE = /^[+0-9][0-9 ()./-]{5,}$/;
const RE_EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const compterChiffres = (s: string) => (s.match(/[0-9]/g) ?? []).length;

/* Elle vit dans `date-locale`, avec le reste du calendrier du produit : les
   champs de saisie s'en servent aussi, et une fiche
   patrimoniale n'a pas à importer le module d'import de leads. Réexportée
   ici : c'est de ce nom-là que l'import parle de sa colonne. */
export { dateNaissanceIso };

const estTelephone = (v: string) => RE_TELEPHONE.test(v) && compterChiffres(v) >= 6;

/**
 * La colonne ressemble-t-elle à ce qu'elle prétend être ? VRAI aussi quand
 * elle est vide : une colonne sans valeur ne contredit rien, seule une
 * colonne PLEINE d'autre chose est un faux en-tête.
 */
function colonneRessembleA(
  donnees: string[][], colonne: number, matche: (v: string) => boolean,
): boolean {
  const valeurs = donnees.map(l => (l[colonne] ?? "").trim()).filter(v => v !== "");
  if (valeurs.length === 0) return true;
  return valeurs.filter(matche).length / valeurs.length > 0.5;
}

/** Repli par contenu : colonne dont la majorité des valeurs non vides matche. */
function chercherParContenu(
  donnees: string[][], nbColonnes: number, matche: (v: string) => boolean,
  exclues: ReadonlySet<number> = new Set(),
): number {
  for (let c = 0; c < nbColonnes; c++) {
    // Une colonne déjà nommée (SIREN, CA, date de purge...) n'est jamais un
    // numéro ni une adresse devinés.
    if (exclues.has(c)) continue;
    const valeurs = donnees.map(l => l[c] ?? "").filter(v => v !== "");
    if (valeurs.length > 0 && valeurs.filter(matche).length / valeurs.length > 0.5) return c;
  }
  return -1;
}

/* ------------------------------------------------------------------ */
/* Analyse                                                             */
/* ------------------------------------------------------------------ */

/** Pourquoi une ligne n'entre pas, ou null si elle entre. */
function motifEcart(nom: string, telephone: string, email: string): LigneEcartee["motif"] | null {
  if (!nom) return "sans nom";
  if (!telephone && !RE_EMAIL.test(email)) return "sans téléphone ni email valide";
  return null;
}

const extraitDe = (l: string[]) =>
  l.map(c => (c ?? "").trim()).filter(c => c !== "").join(", ");

const analyseVide = (): AnalyseImport => ({
  lignes: [], colonnes: null, nbIgnorees: 0, ecartees: [], nbEmailsVides: 0,
});

/* Combien de lignes on lit au-dessus des en-têtes. */
const LIGNES_DE_TITRE_MAX = 10;

const estUneDonnee = (ligne: string[]) => ligne.some((c) => {
  const v = (c ?? "").trim();
  return RE_EMAIL.test(v) || (estTelephone(v) && compterChiffres(v) >= 9);
});

/**
 * LA LIGNE D'EN-TÊTES RÉELLE. Un export Excel porte souvent un titre en A1
 * (« Contacts salon - Lyon - octobre 2026 ») au-dessus des en-têtes : prise
 * pour l'en-tête, la première ligne ne serait pas reconnue, et la lecture
 * positionnelle rendrait « 0 contact à importer » en accusant 41 lignes « sans
 * téléphone ni email valide », en-têtes compris. On cherche, dans les premières
 * lignes et avant la première donnée, celle qui nomme une colonne de nom ; à
 * défaut, la première, comme avant.
 */
function ligneDesEntetes(matrice: string[][]): number {
  const borne = Math.min(matrice.length, LIGNES_DE_TITRE_MAX);
  for (let i = 0; i < borne; i++) {
    if (estUneDonnee(matrice[i])) return 0;
    if (
      chercherColonne(matrice[i], CANDIDATS.nom) !== -1
      || chercherColonne(matrice[i], CANDIDATS_NOM_COMPLET) !== -1
    ) {
      return i;
    }
  }
  return 0;
}

/* ------------------------------------------------------------------ */
/* Le fichier de phoning                                              */
/* ------------------------------------------------------------------ */

type ChampFiche = Exclude<keyof ImporterLeadsLigne,
  keyof ColonnesDetectees | "nom" | "prenom" | "telephone" | "email">;

/** Montant en euros, arrondi : « 1 250 000 € », « 1250000,4 », et les
 *  formes à séparateur de milliers qu'un classeur produit à la lecture
 *  (« 1,250,000 », « 1.250.000 », « 1.250.000,40 ») : SheetJS rend la
 *  cellule FORMATÉE (`raw: false`), pas le nombre. */
export function montantImport(v: string): number | undefined {
  let net = v.replace(/[\s\u00a0\u202f€]/g, "").replace(/\u2212/g, "-");
  if (net === "") return undefined;
  // Négatif comptable : « (1,250,000) ».
  const comptable = net.match(/^\((.*)\)$/);
  if (comptable) net = `-${comptable[1]}`;
  const virgule = net.lastIndexOf(",");
  const point = net.lastIndexOf(".");
  if (virgule !== -1 && point !== -1) {
    // Les deux : le dernier est la décimale, l'autre sépare les milliers.
    net = virgule > point ? net.replace(/\./g, "").replace(",", ".") : net.replace(/,/g, "");
  } else {
    const sep = virgule !== -1 ? "," : point !== -1 ? "." : null;
    if (sep) {
      // Un seul séparateur : des groupes de trois chiffres derrière un
      // premier groupe sans zéro de tête sont des milliers (« 310.000 »,
      // « 1,250,000 ») ; le reste est une décimale (« 12,5 », « 0,250 »).
      const milliers = new RegExp(`^-?[1-9]\\d{0,2}(\\${sep}\\d{3})+$`);
      net = milliers.test(net) ? net.split(sep).join("") : net.replace(",", ".");
    }
  }
  const n = Number(net);
  return Number.isFinite(n) ? Math.round(n) : undefined;
}

/** JJ/MM/AAAA (saisie française) ou M/J/AA (format de date par défaut
 *  d'Excel tel que SheetJS le rend) : l'année à deux chiffres tranche. */
function jourMoisAnnee(s: string): [number, number, number] | null {
  const m = s.trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{2}|\d{4})$/);
  if (!m) return null;
  const [a, b, brute] = [Number(m[1]), Number(m[2]), m[3]];
  const annee = brute.length === 4 ? Number(brute) : 2000 + Number(brute);
  // L'ordre attendu d'abord, l'autre si le mois dépasse 12 (« 19/10/26 »
  // saisi à la française, « 10/19/2026 » d'un Excel américain). Une date qui
  // n'existe dans aucun ordre n'est pas lue : le serveur refuserait tout le
  // fichier.
  const [jour, mois] = brute.length === 4 ? [a, b] : [b, a];
  for (const [j, mo] of [[jour, mois], [mois, jour]]) {
    const d = new Date(Date.UTC(annee, mo - 1, j));
    if (mo >= 1 && mo <= 12 && d.getUTCDate() === j && d.getUTCMonth() === mo - 1) return [j, mo, annee];
  }
  return null;
}

const MOIS = ["janv", "fevr", "mars", "avr", "mai", "juin", "juil", "aout", "sept", "oct", "nov", "dec"];

/** Une tranche d'effectif qu'Excel a prise pour une date (« 6-9 » devenu
 *  « 6 sept. », « 06/09/2025 » ou « 2025-09-06 ») retrouve sa forme. */
export function effectifImport(v: string): string | undefined {
  const s = v.trim();
  if (!s) return undefined;
  const mot = normaliser(s).match(/^(\d{1,2}) ([a-z]+)/);
  if (mot) {
    const i = MOIS.findIndex((m) => mot[2].startsWith(m.slice(0, 3)));
    if (i >= 0) return `${Number(mot[1])}-${i + 1}`;
  }
  const jma = jourMoisAnnee(s);
  if (jma) return `${jma[0]}-${jma[1]}`;
  const iso = s.match(/^\d{4}-(\d{2})-(\d{2})/);
  if (iso) return `${Number(iso[2])}-${Number(iso[1])}`;
  return s;
}

/** Une date du fichier (JJ/MM/AAAA ou ISO) en YYYY-MM-DD. */
function dateImport(v: string): string | undefined {
  const s = v.trim();
  const jma = jourMoisAnnee(s);
  if (jma) {
    const [jour, mois, annee] = jma;
    return `${annee}-${String(mois).padStart(2, "0")}-${String(jour).padStart(2, "0")}`;
  }
  const iso = s.match(/^(\d{4}-\d{2}-\d{2})/);
  return iso ? iso[1] : undefined;
}

const texteImport = (v: string) => v.trim() || undefined;
function anneeImport(v: string): number | undefined {
  const n = Number(v.trim());
  return Number.isInteger(n) && n >= 1900 && n <= 2100 ? n : undefined;
}

/** En-tête EXACT du fichier de phoning vers le champ de la fiche.
 *  Pas de préfixe ici : « ca » en préfixe prendrait « canal », « cabinet ». */
const COLONNES_FICHE_PHONING: Record<string, [ChampFiche, (v: string) => string | number | undefined]> = {
  "annee naissance": ["annee_naissance", anneeImport],
  "siren": ["entreprise_siren", texteImport],
  "forme juridique": ["entreprise_forme", texteImport],
  "ca": ["entreprise_ca", montantImport],
  "resultat net": ["entreprise_resultat", montantImport],
  "exercice finances": ["entreprise_exercice", texteImport],
  "code naf": ["entreprise_naf", texteImport],
  "commune": ["entreprise_ville", texteImport],
  "region": ["entreprise_region", texteImport],
  "operationnelle nom": ["societe_op_nom", texteImport],
  "operationnelle siren": ["societe_op_siren", texteImport],
  "operationnelle ca": ["societe_op_ca", montantImport],
  "operationnelle effectif": ["entreprise_effectif", effectifImport],
  "operationnelle activite": ["entreprise_activite", texteImport],
  "operationnelles autres": ["entreprise_autres", texteImport],
  "commentaire": ["commentaire_import", texteImport],
  "source donnees": ["source_donnees", texteImport],
  "base legale": ["base_legale", texteImport],
  "date collecte": ["date_collecte", dateImport],
  "date purge prevue": ["date_purge", dateImport],
  // L'en-tête que la zone de saisie donne aux colonnes sans champ (voir
  // `analyserMatrice`) : relue, elle les retrouve.
  "informations supplementaires": ["informations_supplementaires", (v) => v.trim() || undefined],
};

/** Position de chaque colonne de fiche présente dans les en-têtes. */
function colonnesFiche(entetes: string[]): [number, ChampFiche, (v: string) => string | number | undefined][] {
  const trouvees: [number, ChampFiche, (v: string) => string | number | undefined][] = [];
  entetes.forEach((entete, i) => {
    const regle = COLONNES_FICHE_PHONING[normaliser(entete ?? "")];
    if (regle && !trouvees.some(([, champ]) => champ === regle[0])) trouvees.push([i, ...regle]);
  });
  return trouvees;
}

/** La colonne déjà relue (zone de saisie) et les colonnes sans champ de
 *  cette ligne, en un seul texte ; rien quand il n'y a rien. */
function informationsSupplementaires(
  iDeja: number | undefined, lignesEnPlus: string[], cellule: (i: number) => string,
): { informations_supplementaires?: string } {
  const texte = [iDeja === undefined ? "" : cellule(iDeja), ...lignesEnPlus]
    .filter((t) => t !== "").join("\n");
  return texte ? { informations_supplementaires: texte } : {};
}

export function analyserMatrice(entree: string[][]): AnalyseImport {
  if (entree.length === 0) return analyseVide();
  const matrice = entree.slice(ligneDesEntetes(entree));

  /* UNE LIGNE COLLÉE SANS EN-TÊTE : si la première ligne passait toujours
     pour l'en-tête, un seul contact collé au format de la zone donnerait
     « 0 contact à importer » sans rien écarter ni rien dire. Un intitulé ne porte
     jamais d'email ni de numéro : une
     première ligne qui en porte est une donnée, lue au format canonique
     (Nom;Prénom;Téléphone;Email), comme quand aucun en-tête n'est reconnu. */
  /* Un numéro, pas une date : `estTelephone` accepte « 2026-10-19 » ou
     « 19/10/2026 », et un vrai en-tête qui porterait une colonne datée
     basculerait tout le fichier en lecture positionnelle. Neuf chiffres au
     moins (un numéro français en compte dix). */
  if (estUneDonnee(matrice[0])) return analyserPositionnel(matrice);

  const entetes = matrice[0];
  const donnees = matrice.slice(1);
  const nbColonnes = Math.max(...matrice.map(l => l.length));

  const iNom = chercherColonne(entetes, CANDIDATS.nom, donnees);
  const iPrenom = chercherColonne(entetes, CANDIDATS.prenom, donnees);
  const iNomComplet = iNom === -1 ? chercherColonne(entetes, CANDIDATS_NOM_COMPLET, donnees) : -1;
  let iTelephone = chercherColonne(entetes, CANDIDATS.telephone, donnees);
  let iEmail = chercherColonne(entetes, CANDIDATS.email, donnees);
  const iTitrePoste = chercherColonne(entetes, CANDIDATS.titre_poste, donnees);
  const iEntreprise = chercherColonne(entetes, CANDIDATS.entreprise, donnees);
  const iLinkedin = chercherColonne(entetes, CANDIDATS.linkedin_url, donnees);
  const iPhoto = chercherColonne(entetes, CANDIDATS.photo_url, donnees);
  const iDateNaissance = chercherColonne(entetes, CANDIDATS.date_naissance, donnees);
  const iCivilite = chercherColonne(entetes, CANDIDATS.civilite, donnees);
  const fiche = colonnesFiche(entetes);

  /* L'en-tête a nommé une colonne « téléphone » : encore faut-il qu'elle
     en contienne. Sur un fichier mal découpé, la colonne société atterrirait
     sous ce nom et un nom de société partirait comme numéro. Une colonne VIDE
     reste acceptée : elle ne ment pas, elle se
     tait, et l'enrichissement remplira. */
  if (iTelephone !== -1 && !colonneRessembleA(donnees, iTelephone, estTelephone)) {
    iTelephone = -1;
  }
  // Téléphone et email peuvent se reconnaître au contenu si l'en-tête est muet.
  if (iTelephone === -1) {
    iTelephone = chercherParContenu(donnees, nbColonnes, estTelephone, new Set(fiche.map(([i]) => i)));
  }
  if (iEmail === -1) iEmail = chercherParContenu(donnees, nbColonnes, v => RE_EMAIL.test(v), new Set(fiche.map(([i]) => i)));

  // Rien de reconnu : comportement livré, 4 colonnes positionnelles après l'en-tête.
  if (iNom === -1 && iNomComplet === -1) {
    return analyserPositionnel(donnees);
  }

  /* Après la détection au contenu, qui déplace téléphone et email.
     RIEN DU FICHIER NE SE PERD : une colonne nommée qu'aucun champ ne
     reçoit (adresse, code postal, département du fichier de phoning, ou ce
     qu'un autre export ajoute) part en
     « Colonne : valeur », commentaire de la fiche. */
  const utilisees = new Set([
    iNom, iPrenom, iNomComplet, iTelephone, iEmail, iTitrePoste, iEntreprise,
    iLinkedin, iPhoto, iDateNaissance, iCivilite, ...fiche.map(([i]) => i),
  ]);
  const enPlus = entetes
    .map((entete, i) => [i, (entete ?? "").trim()] as const)
    .filter(([i, entete]) => entete !== "" && !utilisees.has(i));
  const lignes: ImporterLeadsLigne[] = [];
  const ecartees: LigneEcartee[] = [];
  let nbEmailsVides = 0;
  for (const l of donnees) {
    const cellule = (i: number) => (i >= 0 ? (l[i] ?? "").trim() : "");
    let nom = cellule(iNom);
    let prenom = cellule(iPrenom);
    if (!nom && iNomComplet !== -1) {
      // "Gisèle Weber" : premier mot = prénom, le reste = nom.
      const mots = cellule(iNomComplet).split(/\s+/).filter(Boolean);
      prenom = prenom || (mots.length > 1 ? mots[0] : "");
      nom = mots.length > 1 ? mots.slice(1).join(" ") : (mots[0] ?? "");
    }
    // Plusieurs numéros séparés par | (export d'enrichissement) : le premier fait foi.
    const telephone = telephoneLisible(cellule(iTelephone).split("|")[0].trim());
    const email = cellule(iEmail);
    /* Un nom, et un moyen de JOINDRE. Le téléphone seul ne suffit pas comme
       exigence : un export de prospection par mail n'en porte souvent
       aucun, et le fichier entier serait refusé. C'est
       précisément le lot qu'on enrichit ensuite pour obtenir les numéros. */
    const motif = motifEcart(nom, telephone, email);
    if (motif) {
      if (l.some(c => (c ?? "").trim() !== "")) ecartees.push({ motif, extrait: extraitDe(l) });
      continue;
    }
    if (email && !RE_EMAIL.test(email)) nbEmailsVides++;
    lignes.push({
      nom, prenom: prenom || undefined,
      telephone: telephone || undefined,
      email: RE_EMAIL.test(email) ? email : undefined,
      titre_poste: cellule(iTitrePoste) || undefined,
      entreprise: cellule(iEntreprise) || undefined,
      linkedin_url: cellule(iLinkedin) || undefined,
      photo_url: cellule(iPhoto) || undefined,
      date_naissance: dateNaissanceIso(cellule(iDateNaissance)),
      civilite: civiliteDe(cellule(iCivilite)),
      ...Object.fromEntries(
        fiche
          .map(([i, champ, lire]) => [champ, lire(cellule(i))] as const)
          .filter(([, valeur]) => valeur !== undefined),
      ),
      ...informationsSupplementaires(
        fiche.find(([, champ]) => champ === "informations_supplementaires")?.[0],
        [
          // Une valeur de fiche illisible (« 1 250 k€ », « 2026/10/19 ») ne
          // se perd pas non plus : elle part telle quelle en commentaire.
          ...fiche
            .filter(([i, , lire]) => cellule(i) !== "" && lire(cellule(i)) === undefined)
            .map(([i]) => `${entetes[i].trim()} : ${cellule(i)}`),
          ...enPlus.filter(([i]) => cellule(i) !== "").map(([i, entete]) => `${entete} : ${cellule(i)}`),
        ],
        cellule,
      ),
    });
  }

  return {
    lignes,
    colonnes: {
      nom: iNom !== -1 ? entetes[iNom] : entetes[iNomComplet],
      prenom: iPrenom !== -1 ? entetes[iPrenom] : null,
      telephone: iTelephone !== -1 ? entetes[iTelephone] : "",
      email: iEmail !== -1 ? entetes[iEmail] : null,
      titre_poste: iTitrePoste !== -1 ? entetes[iTitrePoste] : null,
      entreprise: iEntreprise !== -1 ? entetes[iEntreprise] : null,
      linkedin_url: iLinkedin !== -1 ? entetes[iLinkedin] : null,
      photo_url: iPhoto !== -1 ? entetes[iPhoto] : null,
      date_naissance: iDateNaissance !== -1 ? entetes[iDateNaissance] : null,
      civilite: iCivilite !== -1 ? entetes[iCivilite] : null,
    },
    nbIgnorees: ecartees.length,
    ecartees,
    nbEmailsVides,
  };
}

function analyserPositionnel(donnees: string[][]): AnalyseImport {
  const lignes: ImporterLeadsLigne[] = [];
  const ecartees: LigneEcartee[] = [];
  let nbEmailsVides = 0;
  for (const l of donnees) {
    const [nom = "", prenom = "", brut = "", email = ""] = l.map(c => (c ?? "").trim());
    const telephone = telephoneLisible(brut);
    const motif = motifEcart(nom, telephone, email);
    if (motif) {
      if (l.some(c => (c ?? "").trim() !== "")) ecartees.push({ motif, extrait: extraitDe(l) });
      continue;
    }
    if (email && !RE_EMAIL.test(email)) nbEmailsVides++;
    lignes.push({
      nom, prenom: prenom || undefined,
      telephone: telephone || undefined,
      email: RE_EMAIL.test(email) ? email : undefined,
    });
  }
  return { lignes, colonnes: null, nbIgnorees: ecartees.length, ecartees, nbEmailsVides };
}

export function analyserTexte(texte: string): AnalyseImport {
  return analyserMatrice(matriceDepuisTexte(texte));
}

/** Une cellule de la zone de saisie : citée si elle porte le séparateur,
 *  un guillemet ou un saut de ligne (un commentaire d'import en porte). */
const celluleCsv = (v: string | number | undefined) => {
  const s = v === undefined ? "" : String(v);
  return /[;"\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

/** Réécrit les lignes au format canonique de la zone de saisie. Les champs
 *  de fiche du fichier de phoning suivent sous leur en-tête d'origine, et
 *  seulement s'il y en a : relue, la zone les retrouve. */
export function versCsvNormalise(lignes: ImporterLeadsLigne[]): string {
  const fiche = Object.entries(COLONNES_FICHE_PHONING)
    .filter(([, [champ]]) => lignes.some((l) => l[champ] !== undefined));
  const entete = ["Nom;Prénom;Téléphone;Email;Poste;Entreprise;LinkedIn;Photo;Date de naissance;Civilité",
    ...fiche.map(([cle]) => cle.replace(/ /g, "_"))].join(";");
  return [entete,
    ...lignes.map(l => [l.nom, l.prenom ?? "", l.telephone, l.email ?? "",
      l.titre_poste ?? "", l.entreprise ?? "", l.linkedin_url ?? "", l.photo_url ?? "",
      l.date_naissance ?? "", l.civilite ?? "",
      ...fiche.map(([, [champ]]) => l[champ])].map(celluleCsv).join(";")),
  ].join("\n");
}
