/**
 * Formats d'affichage partagés du produit.
 *
 * Une seule définition pour tout le monde : les écrans écrivaient chacun leur
 * `toFixed(2) + "%"`, si bien qu'une même carte affichait « 8 725,00 » à la
 * française au-dessus de « +0.12% » à l'anglaise. Les montants passaient déjà par
 * `Intl`, les pourcentages non.
 */
import { isoAujourdhui, isoDepuisDate } from "@/lib/date-locale";

/**
 * La valeur telle que l'arrondi d'affichage la rend.
 *
 * **Ce qui s'écrit zéro VAUT zéro** pour tout ce qui se décide au signe : le
 * préfixe « + », le moins, la couleur de la perte. `(-0.02).toFixed(1)` rend
 * « -0.0 », et le signe survivrait ainsi à l'arrondi qui l'efface (un « -0,0 % »
 * en rouge, ou « +0,0 % » au-dessus de « -0,0 % », deux zéros de signes opposés).
 *
 * Le zéro négatif de `Number` est normalisé ici, une fois pour toutes : il est
 * égal à 0 mais `Object.is` le distingue et `Math.sign` le propage.
 */
function arrondiAffiche(valeur: number, decimales: number): number {
  const arrondi = Number(valeur.toFixed(decimales));
  return arrondi === 0 ? 0 : arrondi;
}

/**
 * Un pourcentage tel qu'il se lit en français : virgule décimale, espace
 * insécable avant le signe (il ne doit jamais se retrouver seul en début de
 * ligne).
 *
 * `null` rend un tiret **sans le signe** : « - % » se lit comme un pourcentage
 * dont on aurait perdu le chiffre, quand la donnée est simplement absente.
 *
 * Une valeur qui s'arrondit à zéro s'écrit « 0,0 % », sans le moins : voir
 * `arrondiAffiche`.
 */
export function pourcentage(
  valeur: number | null | undefined,
  decimales = 2,
): string {
  if (valeur == null || Number.isNaN(valeur)) return "-";
  // La valeur d'origine est conservée dès qu'elle ne s'annule pas : le rendu ne
  // change alors pas d'un chiffre, seul le zéro signé est neutralisé.
  const affiche = arrondiAffiche(valeur, decimales) === 0 ? 0 : valeur;
  // Espace insécable, écrit en échappement : le glyphe littéral est invisible
  // à la relecture et refusé par eslint (no-irregular-whitespace).
  return `${affiche.toFixed(decimales).replace(".", ",")}\u00a0%`;
}

/**
 * Un nombre nu, à la française : virgule décimale, jamais de point.
 *
 * Pour les grandeurs qui ne portent ni pourcent ni euro et que `pourcentage()`
 * ne peut donc pas servir : Sharpe, DSR, base 100. Elles s'écrivaient en
 * `toFixed()` direct, c'est-à-dire « 1.24 » et « 105.3 » dans une interface
 * française.
 *
 * Même convention que ses voisins : un nul rend un tiret, jamais un zéro.
 */
export function nombre(
  valeur: number | null | undefined,
  decimales = 2,
): string {
  if (valeur == null || Number.isNaN(valeur)) return "-";
  // Jamais de zéro signé, comme `pourcentage`.
  const affiche = arrondiAffiche(valeur, decimales) === 0 ? 0 : valeur;
  return affiche.toFixed(decimales).replace(".", ",");
}

/**
 * Le même, GROUPÉ par milliers : « 8 094,20 ».
 *
 * Pour les niveaux d'indice et de sous-jacent, qui se lisent comme des
 * montants sans porter d'euro : `nombre()` rendrait « 8094,20 ». Le séparateur est
 * celui d'`Intl`, comme partout ; un nul rend un tiret, jamais un zéro.
 */
export function nombreGroupe(
  valeur: number | null | undefined,
  decimales = 2,
): string {
  if (valeur == null || Number.isNaN(valeur)) return "-";
  // Jamais de zéro signé, comme `pourcentage`.
  const affiche = arrondiAffiche(valeur, decimales) === 0 ? 0 : valeur;
  return affiche.toLocaleString("fr-FR", {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
  });
}

/**
 * Les frais de gestion d'un fonds, **formatés** : nul rend un tiret, zéro rend
 * « 0,00 % ».
 *
 * Ce formateur ne décide de rien : il reçoit un taux DÉJÀ résolu. Un zéro
 * brut peut signifier « non publié » ; la règle qui en décide vit chez
 * l'appelant, pas ici.
 */
export function fraisGestionFonds(valeur: number | null | undefined): string {
  return pourcentage(valeur);
}

/**
 * La rétrocession d'un fonds chez un assureur, formatée comme ses frais de
 * gestion : les deux se lisent côte à côte dans les tableaux de fonds, et
 * une différence de format entre deux colonnes voisines se lit comme une
 * différence de nature.
 *
 * Même règle qu'eux : nul = non publié (tiret), zéro = vrai zéro (ne rien
 * rétrocéder est une information).
 */
export function retrocessionFonds(valeur: number | null | undefined): string {
  return pourcentage(valeur);
}



/**
 * Le même, signé : une variation d'indice se lit « +0,12 % », le signe porte
 * l'information autant que le chiffre.
 *
 * **Le signe se décide sur ce qui s'affiche**, pas sur la valeur brute : une
 * performance de +0,02 % lue à une décimale n'est pas une hausse, elle est un
 * zéro, et elle s'écrit comme le zéro de son voisin négatif.
 */
export function pourcentageSigne(
  valeur: number | null | undefined,
  decimales = 2,
): string {
  if (valeur == null || Number.isNaN(valeur)) return "-";
  const signe = arrondiAffiche(valeur, decimales) > 0 ? "+" : "";
  return `${signe}${pourcentage(valeur, decimales)}`;
}




/**
 * La taille d'un fichier déposé, telle qu'elle se lit sous son nom.
 *
 * **Une seule définition, à la française** : un `toFixed(1)` local écrirait
 * « 2.4 Mo » dans une interface où tous les autres nombres passent par `Intl`
 * en français.
 *
 * Le kilo-octet reste rond : la décimale d'un « 512,3 Ko » ne dit rien.
 * `null` rend la chaîne vide, pas un tiret : la ligne d'un document lié ne
 * porte aucune taille, et un tiret s'y lirait comme une taille inconnue.
 */
export function tailleFichier(octets: number | null | undefined): string {
  if (octets == null || Number.isNaN(octets)) return "";
  const ko = octets / 1024;
  if (ko < 1024) return `${Math.round(ko)} Ko`;
  return `${(ko / 1024).toLocaleString("fr-FR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })} Mo`;
}

/**
 * Les chiffres d'une immatriculation, par groupes (F-MAS-15) : le serveur les
 * range en chiffres seuls depuis ADM-6, les écrans les lisent comme le
 * registre. Ce qui n'a pas le compte de chiffres (texte libre d'avant la
 * règle) sort tel quel. Même règle que `rapports/formats.py`.
 */
function grouper(valeur: string, groupes: number[]): string {
  const chiffres = valeur.replace(/\s/g, "");
  if (!/^[0-9]+$/.test(chiffres) || chiffres.length !== groupes.reduce((a, b) => a + b, 0)) {
    return valeur;
  }
  let debut = 0;
  return groupes.map((taille) => chiffres.slice(debut, (debut += taille))).join(" ");
}

/** « 812 345 676 ». */
export function siren(valeur: string): string {
  return grouper(valeur, [3, 3, 3]);
}

/** « 99 000 456 ». */
export function orias(valeur: string): string {
  return grouper(valeur, [2, 3, 3]);
}

/** Un montant en euros, sans centimes : la convention des écrans financiers.
 *  Ce qui s'arrondit à zéro s'écrit « 0 € » : `Intl` gardait le signe de
 *  -0 et de -0,4 (« -0 € »), comme `pourcentage` le neutralise déjà. */
export function euros(valeur: number | null | undefined): string {
  if (valeur == null || Number.isNaN(valeur)) return "-";
  return new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency: "EUR",
    maximumFractionDigits: 0,
  }).format(Math.abs(valeur) < 0.5 ? 0 : valeur);
}

/**
 * Le même montant AVEC ses centimes : « 1 313,18 € ».
 *
 * **Pour les rares surfaces qui les gardent** : un tableau de rémunération
 * montré au client affiche les centimes (« 1 313,18 € », « 1 433,25 € »).
 * Quatre lignes arrondies à l'unité donneraient un total juste de 842 sous une colonne
 * qui ne s'additionne pas, ce qui se lit comme une erreur de l'outil sur un
 * document montré au client.
 *
 * Partout ailleurs c'est `euros`, à l'unité : sur un encours, le centime est
 * du bruit. Écrit ici plutôt qu'en `Intl.NumberFormat` local.
 */
export function eurosAvecCentimes(valeur: number | null | undefined): string {
  if (valeur == null || Number.isNaN(valeur)) return "-";
  return new Intl.NumberFormat("fr-FR", {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    // Jamais « -0,00 € », comme `euros`.
  }).format(arrondiAffiche(valeur, 2) === 0 ? 0 : valeur);
}

/**
 * Les séparateurs de milliers qu'une saisie peut porter : l'espace ordinaire,
 * l'insécable, et l'insécable ÉTROIT que pose `Intl` en français. Les trois se
 * retirent, un seul s'écrit.
 */
const SEPARATEURS_MILLIERS = /[\s\u00a0\u202f]/g;

/** Le séparateur que le produit ÉCRIT : celui d'`Intl` (`euros`, les tuiles,
 *  les tableaux). Un montant se lit pareil dans sa case et dans son total. */
const FINE = "\u202f";

/**
 * La ponctuation double (`? ! : ;`) recollée à son mot par une espace fine
 * INSÉCABLE, la règle du français écrit.
 *
 * **Le motif** : éviter de revenir à la ligne pour un seul point d'interrogation.
 * « Avez-vous déjà géré un portefeuille diversifié (plusieurs classes d'actifs) »
 * tenait sur sa ligne, et le « ? » partait seul à la suivante - une ligne entière
 * pour un caractère.
 *
 * L'espace ordinaire d'un libellé venu de la base est un point de coupure
 * pour le navigateur ; l'espace fine insécable n'en est pas un, et c'est
 * par ailleurs ce que la typographie française demande. Deux problèmes, une
 * correction. Une ponctuation déjà collée (`?`) ou déjà fine n'est pas
 * touchée : on ne fabrique pas d'espace là où l'auteur n'en a pas mis.
 */
export function ponctuationFrancaise(texte: string): string {
  // Échappements et non glyphes littéraux : une espace insécable dans une
  // classe de caractères ne se distingue pas d'une espace ordinaire à la
  // relecture (même convention que `SEPARATEURS_MILLIERS` ci-dessus).
  return texte.replace(/[\s\u00a0]+([?!:;])/g, `${FINE}$1`);
}

/**
 * Ce qu'on STOCKE d'un montant saisi : la frappe sans ses séparateurs de
 * milliers. Le bilan garde des chiffres nus (« 100000 »), comme avant :
 * l'espace est un fait d'affichage, il n'entre jamais en base.
 */
export function montantSaisi(texte: string): string {
  return texte.replace(SEPARATEURS_MILLIERS, "");
}




/**
 * Un montant du bilan tel qu'il s'AFFICHE dans sa case : groupé par milliers
 * (« 100 000 ») : « 100000 » se compte au lieu de se lire.
 *
 * Le groupement se fait à la main plutôt que par `Intl` : la frappe en cours
 * n'est pas encore un nombre (« 1250, » pendant qu'on tape les centimes, un
 * zéro de tête qu'on n'a pas fini d'effacer), et un aller-retour par `Number`
 * la réécrirait sous les doigts. Le séparateur reste celui d'`Intl`.
 *
 * Ce qui n'est pas un nombre est rendu TEL QUEL : on n'abîme jamais une saisie
 * qu'on ne comprend pas (« environ 100000 » reste ce que le conseiller a
 * écrit).
 */
export function montantGroupe(texte: string): string {
  const brut = montantSaisi(texte);
  const decoupe = /^(-?)(\d+)([.,]\d*)?$/.exec(brut);
  if (!decoupe) return texte;
  const [, signe, entiers, decimales = ""] = decoupe;
  return `${signe}${entiers.replace(/\B(?=(\d{3})+(?!\d))/g, FINE)}${decimales}`;
}

/**
 * Le nombre que porte un montant saisi : séparateurs de milliers retirés,
 * virgule décimale du clavier français acceptée, rien de lisible valant zéro.
 *
 * C'est la traduction inverse de `montantGroupe`, et elle a un intérêt propre
 * parce que les cases de montant sont des champs TEXTE : un `Number("1250,")`
 * rend `NaN`, qu'un `|| 0` transformerait en zéro silencieux au moment
 * d'enregistrer. C'est ici que la virgule se traduit.
 */
export function montantEnNombre(texte: string | null | undefined): number {
  /* Un montant stocké en NOMBRE (import, script) ferait planter l'écran
     (`replace` d'un nombre) ; le serveur le lit. */
  const brut = nombreSansMilliers(montantSaisi(String(texte ?? "")));
  // La notation scientifique n'est pas un montant tapé : `parseFloat` lisait
  // « 1e5 » comme 100 000 et l'enregistrait sans question. Elle vaut zéro,
  // comme tout ce qui ne se lit pas.
  if (/\d[eE]/.test(brut)) return 0;
  const nombre = parseFloat(brut.replace(",", "."));
  return Number.isFinite(nombre) ? nombre : 0;
}

/**
 * Les milliers ponctuels qui ne se discutent pas, retirés : un point suivi d'une
 * virgule décimale (« 1.234,56 »), plusieurs points (« 1.234.567 »), et l'inverse
 * à l'anglaise (« 1,234.56 »).
 *
 * **Un seul séparateur reste la décimale**, trois chiffres derrière compris :
 * cette lecture sert aussi les TAUX du bilan (crédit à « 1,125 », assurance
 * emprunteur à « 0,345 »). La règle plus stricte des montants, qui lit
 * « 1.234 » comme un millier, vit dans la case de saisie d'un montant
 * (`montantSansMilliers`), pas ici. Même règle côté serveur
 * (`services/montants.py`, `routers/base_client.py`).
 */
export function nombreSansMilliers(brut: string): string {
  // Le « + » de tête comme au serveur (`[+-]?`, relecture de nuit 3 V3-03) :
  // « +1.234,56 » valait 1 234,56 au bilan imprimé et 1,234 à l'écran.
  if (/^[+-]?\d{1,3}(?:\.\d{3})+,\d*$/.test(brut) || /^[+-]?\d{1,3}(?:\.\d{3}){2,}$/.test(brut)) {
    return brut.replace(/\./g, "");
  }
  if (/^[+-]?\d{1,3}(?:,\d{3})+\.\d*$/.test(brut) || /^[+-]?\d{1,3}(?:,\d{3}){2,}$/.test(brut)) {
    return brut.replace(/,/g, "");
  }
  return brut;
}

/** Le point (ou la virgule) des milliers : un premier groupe sans zéro de
 *  tête, puis des groupes de trois, puis la décimale de l'autre signe. */
const MILLIERS_A_POINTS = /^(-?[1-9]\d{0,2}(?:\.\d{3})+)(,\d*)?$/;
// Deux groupes ou plus suffisent sans décimale (« 1,234,567 ») : un seul
// (« 1,234 ») reste ambigu, décimale française ou millier anglais.
const MILLIERS_A_VIRGULES = /^(-?[1-9]\d{0,2}(?:,\d{3})+)(\.\d*)$|^(-?[1-9]\d{0,2}(?:,\d{3}){2,})()$/;
const UN_SEUL_SEPARATEUR = /^-?\d*(?:[.,](\d*))?$/;

/**
 * Un montant frappé, ses séparateurs de milliers ponctuels retirés : « 1.234,56 »
 * rend « 1234,56 », « 1.234 » rend « 1234 », « 1,234.56 » rend « 1234.56 ». Le
 * point lu comme décimale faisait de « 1.234,56 » 1,23 €, sans un mot.
 *
 * Un montant n'a que deux décimales : un séparateur suivi de trois chiffres
 * ou plus ne peut être une décimale. Après un point, c'est donc un groupe de
 * milliers ; après une virgule (« 1,234 »), c'est ambigu - la décimale
 * française ou le millier anglais - et la fonction rend `null` plutôt que de
 * deviner. `null` aussi pour ce qui n'est pas un nombre. L'espace des
 * milliers est déjà retirée (`montantSaisi`).
 */
export function montantSansMilliers(brut: string): string | null {
  const aPoints = MILLIERS_A_POINTS.exec(brut);
  if (aPoints) return `${aPoints[1].replace(/\./g, "")}${aPoints[2] ?? ""}`;
  const aVirgules = MILLIERS_A_VIRGULES.exec(brut);
  if (aVirgules) {
    const entiers = aVirgules[1] ?? aVirgules[3];
    return `${entiers.replace(/,/g, "")}${aVirgules[2] ?? ""}`;
  }
  const simple = UN_SEUL_SEPARATEUR.exec(brut);
  if (!simple) return null;
  return (simple[1] ?? "").length > 2 ? null : brut;
}

/** Une frappe faite de chiffres et de séparateurs que `montantSansMilliers`
 *  ne sait pas lire : celle-là se signale, une phrase libre (« environ
 *  100000 ») non. */
export function montantAmbigu(texte: string): boolean {
  const brut = montantSaisi(texte);
  return /^-?[\d.,]+$/.test(brut) && montantSansMilliers(brut) === null;
}

/** L'espace entre un montant et son unité : insécable (U+00A0), celle
 *  qu'`Intl.NumberFormat("fr-FR")` pose avant « € » dans `euros` (les
 *  milliers prennent la fine, U+202F). */
const ESPACE_UNITE = "\u00A0";

/**
 * Montant compact des chiffres et cartes du pipe : « 45 k€ », « 1,2 M€ »,
 * « 128 Md€ ».
 *
 * Une seule définition pour tout le CRM. La décimale des millions s'écrit à
 * la française (virgule), comme tous les nombres du produit.
 *
 * **Palier milliard** : rare au patrimoine d'un foyer, mais « 1,2 Md€ » vaut
 * mieux que « 1200 M€ ».
 *
 * **ESPACE INSÉCABLE AVANT L'UNITÉ ET « k » MINUSCULE** : la même convention
 * que `euros` (« 139 874 € »), une espace insécable que la ligne ne coupe
 * jamais ; le préfixe kilo du système international.
 */
export function montantCompact(valeur: number | null | undefined): string {
  if (valeur == null || Number.isNaN(valeur)) return "-";
  // Le signe se réapplique après coup : le palier se lit sur la valeur absolue,
  // sinon un négatif sortait brut (« -2500000€ »).
  // Jamais de zéro signé : -0,4 donnerait « -0€ ».
  const abs = Math.abs(valeur);
  const signe = valeur < 0 && Math.round(abs) !== 0 ? "-" : "";
  // Palier M€ dès 999 500 : 999 600 arrondi en k€ donnait « 1000 k€ ».
  // Même garde au milliard : 999 960 000 arrondi en M€ donnait « 1000 M€ ».
  if (abs >= 999_950_000) {
    return `${signe}${(abs / 1_000_000_000).toFixed(1).replace(".0", "").replace(".", ",")}${ESPACE_UNITE}Md€`;
  }
  if (abs >= 999_500) {
    return `${signe}${(abs / 1_000_000).toFixed(1).replace(".0", "").replace(".", ",")}${ESPACE_UNITE}M€`;
  }
  // Palier k€ dès 999,5, même garde : 999,5 arrondi en euros donnait « 1000 € ».
  if (abs >= 999.5) return `${signe}${(abs / 1_000).toFixed(0)}${ESPACE_UNITE}k€`;
  return `${signe}${Math.round(abs)}${ESPACE_UNITE}€`;
}

/**
 * Une durée en années, **ronde dès qu'elle l'est** : on parle d'années en
 * chiffres ronds.
 *
 * Les durées se calculent en jours divisés par 365,25 : un produit à dix ans
 * s'affichait « 10,0 ans » quand son échéance tombait pile, « 10,01 » sinon.
 * La décimale ne se garde que lorsqu'elle dit quelque chose, un rappel à
 * 2,5 ans par exemple : elle n'est alors pas un arrondi mais une date de
 * constatation, et l'effacer avancerait le rappel d'un semestre.
 */
export function dureeEnAns(valeur: number | null | undefined): string {
  if (valeur == null || !Number.isFinite(valeur)) return "-";
  const chiffre = valeur.toFixed(1).replace(/\.0$/, "").replace(".", ",");
  // « Durée 1 an », pas « 1 ans » : le rappel à la première constatation d'un
  // annuel dure un an, et la faute se lisait sur sa carte de scénario. Le
  // singulier tient jusqu'à deux exclu, comme en français (« 1,5 an »).
  return `${chiffre} ${Math.abs(valeur) < 2 ? "an" : "ans"}`;
}

/*
 * Dates. Quatre conventions vivaient en copies locales dans le périmètre
 * CRM ; chacune a désormais une seule définition. Une date absente rend
 * « - », comme les montants.
 */

/** Une valeur de date telle que les formats la reçoivent : une chaîne
 *  calendaire « YYYY-MM-DD » s'ancre à minuit LOCAL (`new Date("2026-08-14")`
 *  seule vaut minuit UTC, soit la veille à l'ouest de Greenwich) ; un
 *  horodatage complet ou une Date passent tels quels. Point de vérité
 *  unique : la précaution qui ne couvrait que dateLongueAvecJour vaut pour tous
 *  les formats de date. */
export function dateDepuisValeur(valeur: string | Date): Date {
  if (valeur instanceof Date) return valeur;
  return /^\d{4}-\d{2}-\d{2}$/.test(valeur)
    ? new Date(`${valeur}T00:00:00`)
    : new Date(valeur);
}

/** Date courte à la française : « 13/08/2026 ». */
export function dateCourte(valeur: string | Date | null | undefined): string {
  if (!valeur) return "-";
  return dateDepuisValeur(valeur).toLocaleDateString("fr-FR");
}

/**
 * Le jour de Paris, en AAAA-MM-JJ : celui du serveur (`aujourdhui_paris`). Une date limite
 * (fil d'actualité des assureurs, TB-02) se compte sur ce jour, pas sur l'horloge d'un
 * poste mal réglé ou à l'étranger.
 */
export function jourDeParis(instant: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris", year: "numeric", month: "2-digit", day: "2-digit" })
    .format(instant);
}


/** Décalage de Paris par rapport à UTC, en minutes, à l'instant donné. */
function decalageParisMinutes(instant: Date): number {
  const p = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Paris", hourCycle: "h23",
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  }).formatToParts(instant);
  const v = (t: string) => Number(p.find((x) => x.type === t)?.value);
  const commeUtc = Date.UTC(v("year"), v("month") - 1, v("day"), v("hour"), v("minute"));
  return Math.round((commeUtc - Math.floor(instant.getTime() / 60_000) * 60_000) / 60_000);
}

/**
 * Un `datetime-local` saisi (heure de Paris, sans fuseau) en instant ISO.
 * Le champ n'a pas de fuseau : on lui donne celui de Paris, jamais celui du
 * poste, pour que « 10h00 » soit 10h00 à Paris où que soit le conseiller.
 */
export function saisieParisVersIso(saisie: string): string {
  const [jour, heure = "00:00"] = saisie.split("T");
  const [a, m, j] = jour.split("-").map(Number);
  const [h, mi] = heure.split(":").map(Number);
  const naif = Date.UTC(a, m - 1, j, h, mi);
  // Deux passes : le décalage se lit à l'instant visé, qu'on ne connaît
  // qu'une fois le décalage appliqué (changement d'heure).
  let instant = naif - decalageParisMinutes(new Date(naif)) * 60_000;
  instant = naif - decalageParisMinutes(new Date(instant)) * 60_000;
  return new Date(instant).toISOString();
}

/**
 * « 09/11/2026 », le jour de Paris d'un instant, vide si la valeur est illisible.
 * Pour une date de lecture où l'heure n'apporte rien (« Lue le » : le jour
 * suffit). 23h30 UTC le 11 se lit le 12.
 */
export function dateParis(valeur: string | Date | null | undefined): string {
  if (!valeur) return "";
  const d = dateDepuisValeur(valeur);
  if (Number.isNaN(d.getTime())) return "";
  const [annee, mois, jour] = jourDeParis(d).split("-");
  return `${jour}/${mois}/${annee}`;
}

/**
 * « 09/11/2026 à 22h05 », à l'heure de Paris, vide si la valeur est illisible.
 *
 * POURQUOI PARIS ET NON LE FUSEAU DU NAVIGATEUR : `lu_le` est servi en UTC (« Z »)
 * et le CGP lit l'heure de son horloge. Une lecture de 22h05 à Paris ne doit pas
 * devenir 21h05 pour un poste mal réglé ni l'inverse.
 */
export function dateHeureParis(valeur: string | Date | null | undefined): string {
  if (!valeur) return "";
  const d = dateDepuisValeur(valeur);
  if (Number.isNaN(d.getTime())) return "";
  const parties = new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(d);
  const p = (type: string) => parties.find((x) => x.type === type)?.value ?? "";
  return `${p("day")}/${p("month")}/${p("year")} à ${p("hour")}h${p("minute")}`;
}

/**
 * Depuis combien de temps, en clair : « aujourd'hui », « hier », « il y a 3
 * jours », « il y a 2 semaines ».
 *
 * POURQUOI UN DÉLAI ET PAS UNE DATE (une enveloppe partie en signature : faut-il
 * relancer, depuis quand est-elle partie ?). Une date oblige à compter de
 * tête pour savoir s'il est temps de relancer ; le délai répond à la question
 * qu'on se pose vraiment. La date reste, en second : c'est elle qu'on oppose en
 * cas de contrôle.
 *
 * DATE ABSOLUE AU-DELÀ DE QUATORZE JOURS : « il y a 43 semaines » ne se lit pas,
 * « 13 août » se lit. Une date à venir passe aussi en date absolue. En deçà, le
 * jour compte.
 *
 * Compte en JOURS CIVILS, pas en tranches de 24 heures : un envoi d'hier à
 * 23 h est « hier » ce matin, pas « aujourd'hui ».
 */
export function delaiDepuis(
  valeur: string | Date | null | undefined,
  maintenant: Date = new Date(),
): string {
  if (!valeur) return "";
  const debut = dateDepuisValeur(valeur);
  if (Number.isNaN(debut.getTime())) return "";
  const minuit = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const jours = Math.round(
    (minuit(maintenant).getTime() - minuit(debut).getTime()) / 86_400_000,
  );
  // Une date à venir ne se raconte pas en « il y a » : elle s'écrit en date
  // absolue plutôt que de laisser une ligne vide.
  if (jours < 0) return dateJourMois(debut);
  if (jours === 0) return "aujourd'hui";
  if (jours === 1) return "hier";
  if (jours <= 14) return `il y a ${jours} jours`;
  // Au-delà de quatorze jours, « il y a 43 semaines » ne se lit pas : date absolue.
  return dateJourMois(debut);
}

/** Jour et mois abrégé : « 13 août » (badges, cartes du pipe). L'année
 *  s'ajoute quand ce n'est pas l'année en cours : une relance posée au 1er
 *  janvier 2020 se lirait sinon « 1 janv. », c'est-à-dire janvier prochain. */
export function dateJourMois(valeur: string | Date | null | undefined): string {
  if (!valeur) return "-";
  const date = dateDepuisValeur(valeur);
  return date.toLocaleDateString("fr-FR", {
    day: "numeric",
    month: "short",
    ...(date.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}),
  });
}

/** La date d'un écran : « 01/06/2040 », comme `dateCourte`.
 *
 *  Dates toujours au format JJ/MM/AAAA, y compris la date de fin de crédit
 *  (pas « 1er juin 2040 ») ; une date au fil d'une phrase garde `dateDansPhrase`.
 *  */
export function dateMoyenne(valeur: string | Date | null | undefined): string {
  return dateCourte(valeur);
}

/**
 * Une graduation d'axe de graphe : « 01 sept. », sans l'année.
 *
 * **LE SEUL ENDROIT OÙ UNE DATE PERD SON ANNÉE**, et il a une raison de
 * place : un axe porte dix à trente graduations sur la largeur d'une carte,
 * une date complète s'y chevaucherait. L'année se lit dans le sous-titre de
 * la page, qui dit la plage.
 *
 * Jour sur DEUX chiffres, contrairement à `dateJourMois` : les graduations
 * d'un axe doivent avoir la même largeur, sinon l'espacement des étiquettes
 * bouge d'un point à l'autre.
 */
export function dateAxeGraphe(valeur: string | Date | null | undefined): string {
  if (!valeur) return "-";
  return dateDepuisValeur(valeur).toLocaleDateString("fr-FR", {
    day: "2-digit", month: "short",
  });
}

/**
 * La même graduation pour un bucket HEBDOMADAIRE : « S. 01 sept. ».
 *
 * Le préfixe distingue la semaine du jour sur un axe où seule la granularité
 * change : « 01 sept. » et « 08 sept. » côte à côte ne disent pas s'ils
 * comptent un jour ou sept. La date est celle du PREMIER jour du bucket.
 */
export function dateAxeSemaine(valeur: string | Date | null | undefined): string {
  if (!valeur) return "-";
  return `S. ${dateAxeGraphe(valeur)}`;
}

/** Date dans une phrase : « 1er oct. 2026 », « 19 oct. 2026 » (pas « Du 01
 *  oct. 2026 »). Le premier du mois s'écrit « 1er », et aucun jour ne prend de
 *  zéro. */
export function dateDansPhrase(valeur: string | Date | null | undefined): string {
  if (!valeur) return "-";
  const date = dateDepuisValeur(valeur);
  const reste = date.toLocaleDateString("fr-FR", { month: "short", year: "numeric" });
  return `${date.getDate() === 1 ? "1er" : date.getDate()} ${reste}`;
}

/** Date longue, mois en toutes lettres : « 13 août 2026 » (journal). */
export function dateLongue(valeur: Date | string | null | undefined): string {
  if (!valeur) return "-";
  return dateDepuisValeur(valeur).toLocaleDateString("fr-FR", {
    day: "numeric", month: "long", year: "numeric",
  });
}

/** Date longue avec le jour de semaine : « Vendredi 14 août 2026 »
 *  (section Rendez-vous de la fiche). L'entrée est un jour calendaire sans
 *  horaire (« 2026-08-14 ») : tronquée au jour puis ancrée à minuit LOCAL
 *  par dateDepuisValeur.
 *
 *  LE JOUR PREND SA MAJUSCULE : la chaîne ouvre une ligne de carte, elle n'est
 *  jamais enchâssée dans une phrase. `fr-FR` rend le jour en bas de casse, seule
 *  la première lettre change
 *  - le reste de la date n'est pas retouché.
 *
 *  La date en JJ/MM/AAAA, le jour gardé devant (« Vendredi 14/08/2026 »). */
export function dateLongueAvecJour(valeur: string | null | undefined): string {
  if (!valeur) return "-";
  const date = dateDepuisValeur(valeur.slice(0, 10));
  const jour = date.toLocaleDateString("fr-FR", { weekday: "long" });
  return `${jour.charAt(0).toUpperCase()}${jour.slice(1)} ${dateCourte(date)}`;
}

/** Date et heure courtes : « 13/08/2026 14:05 » (historique horodaté). */
export function dateHeure(valeur: string | Date | null | undefined): string {
  if (!valeur) return "-";
  return dateDepuisValeur(valeur).toLocaleString("fr-FR", {
    dateStyle: "short", timeStyle: "short",
  });
}

/** Salutation du Tableau de bord : « Bonjour » avant 18h, « Bonsoir »
 *  après. Heure de PARIS et pas du poste : le produit vit à l'heure de
 *  Paris (même doctrine que le jour métier du back, services/horloge.py). */
export function salutationSelonHeure(maintenant: Date = new Date()): string {
  // `formatToParts` : le rendu jetterait un littéral (« 18 h ») dans la
  // conversion. Le % 24 avale le « 24 » que certains moteurs rendent à minuit.
  const heure = new Intl.DateTimeFormat("fr-FR", {
    hour: "numeric", hour12: false, timeZone: "Europe/Paris",
  })
    .formatToParts(maintenant)
    .find((partie) => partie.type === "hour")?.value;
  return Number(heure ?? 0) % 24 >= 18 ? "Bonsoir" : "Bonjour";
}

/** La date du jour en toutes lettres : « vendredi 14 août 2026 » (bandeau
 *  du Tableau de bord). Même fuseau que la salutation juste au-dessus
 *  (Paris) : un poste à l'étranger ne lit jamais « Bonjour » sur la date
 *  de la veille. Formée depuis un objet Date, jamais depuis une chaîne
 *  « AAAA-MM-JJ » reparsée (précaution minuit UTC du repo). */
export function dateDuJourEnToutesLettres(maintenant: Date = new Date()): string {
  return maintenant.toLocaleDateString("fr-FR", {
    weekday: "long", day: "numeric", month: "long", year: "numeric",
    timeZone: "Europe/Paris",
  });
}

/** Nombre de JOURS CALENDAIRES locaux écoulés depuis `valeur`. Jamais des
 *  tranches de 24 h : un dépôt de 23h50 lu à 0h10 a un jour, pas zéro.
 *  Négatif pour une date à venir, l'appelant décide de ce qu'il en dit. */
function ecartEnJours(
  valeur: string | Date,
  maintenant: Date = new Date(),
): number {
  const minuitLocal = (d: Date) =>
    new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  return Math.round(
    (minuitLocal(maintenant) - minuitLocal(dateDepuisValeur(valeur))) /
      86_400_000,
  );
}

/** Le même écart, dit comme on parle : « aujourd'hui », « hier »,
 *  « il y a N jours ». */
export function dateRelativeJours(
  valeur: string | Date,
  maintenant: Date = new Date(),
): string {
  const ecart = ecartEnJours(valeur, maintenant);
  if (ecart <= 0) return "aujourd'hui";
  if (ecart === 1) return "hier";
  return `il y a ${ecart} jours`;
}

/** Heure d'un rendez-vous à l'écran : « 14h30 », minutes nulles
 *  omises (« 9h »). Minuit garde son double zéro (« 00h », « 00h30 ») :
 *  « 0h » se lit comme un bug, pas comme une heure. Accepte le format API
 *  (« 14:30:00 ») comme celui d'un input time (« 14:30 ») ; nul ou vide ->
 *  chaîne vide. */
export function heureCourte(heure: string | null | undefined): string {
  if (!heure) return "";
  const [heures, minutes = "00"] = heure.split(":");
  const affiche = Number(heures) === 0 ? "00" : String(Number(heures));
  return minutes === "00" ? `${affiche}h` : `${affiche}h${minutes}`;
}

/** Libellé court de la date d'un rendez-vous à venir (widget « Rendez-vous
 *  des prochains jours », Tableau de bord) : « Aujourd'hui », « Demain », sinon
 *  la date courte habituelle (« lun. 17 août »). `dateISO` au format YYYY-MM-DD,
 *  jamais reparsé en `Date` directement : minuit UTC daterait d'hier après le
 *  coucher du soleil en France (même précaution que `isoAujourdhui`). */
export function dateProchainRdvCourte(
  dateISO: string,
  aujourdhui: string = isoAujourdhui(),
): string {
  if (dateISO === aujourdhui) return "Aujourd'hui";
  const demain = dateDepuisValeur(aujourdhui);
  demain.setDate(demain.getDate() + 1);
  if (dateISO === isoDepuisDate(demain)) return "Demain";
  return dateDepuisValeur(dateISO).toLocaleDateString("fr-FR", {
    weekday: "short", day: "numeric", month: "short",
  });
}
