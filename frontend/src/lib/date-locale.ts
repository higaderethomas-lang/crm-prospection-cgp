/**
 * Dates calendaires en heure LOCALE, jamais en UTC : `new
 * Date().toISOString().split("T")[0]` décale la date en soirée dans un
 * fuseau à l'est d'UTC (France). Point de vérité unique : tout composant qui compose un
 * « YYYY-MM-DD » local s'y réfère.
 */

/** ISO « YYYY-MM-DD » d'une Date, depuis ses composantes LOCALES. */
export function isoDepuisDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** La date du jour, « YYYY-MM-DD » local. */
export function isoAujourdhui(): string {
  return isoDepuisDate(new Date());
}

/**
 * "12/05/1986" (français, jour d'abord) ou "1986-05-12" (ISO) vers ISO
 * YYYY-MM-DD ; undefined pour tout le reste (texte libre, date impossible) :
 * on n'importe que du sûr, une cellule illisible ne bloque jamais la ligne.
 *
 * Venue de `import-leads`, qui la réexporte : elle sert
 * maintenant AUSSI aux champs de saisie, et le module d'import n'est pas
 * l'endroit où va vivre le calendrier du produit.
 *
 * Jour et mois non complétés acceptés des DEUX côtés (« 1986-5-12 ») : c'est
 * ce que `datetime.strptime` fait côté serveur, et la mention affichée sous le
 * champ mentirait sur une valeur que le serveur, lui, retient. La sortie est
 * toujours complétée, l'appelant n'a pas à s'en soucier.
 */
export function dateNaissanceIso(valeur: string): string | undefined {
  const v = valeur.trim();
  let annee: number, mois: number, jour: number;
  let m = v.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  if (m) {
    [jour, mois, annee] = [Number(m[1]), Number(m[2]), Number(m[3])];
  } else {
    m = v.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
    if (!m) return undefined;
    [annee, mois, jour] = [Number(m[1]), Number(m[2]), Number(m[3])];
  }
  const date = new Date(Date.UTC(annee, mois - 1, jour));
  const reelle = date.getUTCFullYear() === annee
    && date.getUTCMonth() === mois - 1 && date.getUTCDate() === jour;
  if (!reelle) return undefined;
  /* L'ANNÉE SE COMPLÈTE AUSSI. « 0999-01-01 » rendait
     « 999-01-01 » : un ISO malformé, refusé par le serveur, et surtout une
     chaîne que `dateNaissanceRetenue` comparait caractère à caractère au jour
     courant - « 9 » passe après « 2 », l'écran aurait annoncé une naissance à
     venir pour l'an 999. */
  return [
    String(annee).padStart(4, "0"),
    String(mois).padStart(2, "0"),
    String(jour).padStart(2, "0"),
  ].join("-");
}

/**
 * Ce que le SERVEUR retiendra d'une date de naissance saisie, ou undefined.
 *
 * Jumelle exacte de `services/date_naissance.date_naissance_retenue` côté
 * back : deux formats, un vrai jour du calendrier, jamais à venir ni plus
 * vieille de 120 ans. C'est elle
 * qui décide si la valeur descend sur `personne.date_naissance` - la colonne
 * des anniversaires, du criblage des gels et sanctions, et du rapport LCB-FT.
 *
 * PAS `dateNaissanceIso` SEULE :
 * « 3000-12-31 » est un vrai jour du calendrier, l'écran ne disait donc rien,
 * et le serveur la jetait quand même parce qu'elle est à venir.
 *
 * PAS NON PLUS LA MÊME QUE L'IMPORT : une naissance à venir dans un fichier
 * est refusée en 422 qui NOMME la ligne fautive, elle n'y
 * est pas silencieusement ignorée. D'où deux fonctions et non une.
 */
export function dateNaissanceRetenue(saisie: string): string | undefined {
  const iso = dateNaissanceIso(saisie);
  if (iso === undefined || iso > isoAujourdhui() || iso < isoNaissanceLaPlusAncienne()) {
    return undefined;
  }
  return iso;
}

/** Le jour d'il y a 120 ans : en deçà, une naissance est une faute de
 *  saisie (« 01/01/1880 » ne doit pas passer sans un signe). Même borne
 *  qu'au serveur (`services/date_naissance`). */
function isoNaissanceLaPlusAncienne(): string {
  const aujourdhui = isoAujourdhui();
  return `${String(Number(aujourdhui.slice(0, 4)) - 120).padStart(4, "0")}${aujourdhui.slice(4)}`;
}

/**
 * Ce qu'il faut écrire SOUS le champ, ou rien.
 *
 * Une date impossible ne se refuse pas (l'enregistrement passe), elle se DIT
 * là où le conseiller tape. Sinon, elle passerait en 200, serait stockée
 * telle quelle et disparaîtrait des surfaces qui lisent la colonne : personne
 * ne serait averti.
 *
 * DEUX PHRASES ET NON UNE : « date invalide » ne dit ni ce qui se passe, ni
 * quoi corriger. Chacune tient sur une ligne, dit d'abord la conséquence puis
 * la cause, et rien de plus - le produit ne veut pas de métacommentaire.
 */
export function noteDateNaissance(saisie: string): string | undefined {
  if (saisie.trim() === "") return undefined;
  if (dateNaissanceIso(saisie) === undefined) {
    return "Date non retenue : attendu JJ/MM/AAAA.";
  }
  if (dateNaissanceRetenue(saisie) === undefined) {
    return (dateNaissanceIso(saisie) as string) > isoAujourdhui()
      ? "Date non retenue : naissance à venir."
      : "Date non retenue : plus de 120 ans.";
  }
  return undefined;
}

/**
 * Les barres obliques se placent d'elles-mêmes
 * pendant la saisie d'une date JJ/MM/AAAA. On ne garde que les chiffres (huit
 * au plus) et on repose les barres après le jour et après le mois.
 *
 * EN EFFAÇANT, on ne remet pas la barre qu'on vient d'enlever : sans cette
 * règle, « 12/ » + retour arrière redonnait « 12/ » et le curseur ne pouvait
 * plus reculer.
 *
 * Une ANNÉE SEULE héritée (« 2010 », personnes rattachées d'avant) se
 * vide à la première frappe et seul ce qui vient d'être tapé reste : taper « 1 »
 * donnait « 20/10/1 ». Effacer la vide aussi (« 201 » n'est pas un début de date).
 * L'année reste lisible (`ageDepuis`) tant qu'on n'y touche pas ; un collage
 * par-dessus la remplace.
 */
export function saisieDateEnCours(valeur: string, precedent = ""): string {
  const anneeSeuleHeritee = /^\d{4}$/.test(precedent);
  if (anneeSeuleHeritee && valeur.length < precedent.length) return "";
  const saisie = anneeSeuleHeritee && valeur.length > precedent.length
    ? ceQuiVientDEtreTape(valeur, precedent) : valeur;
  const chiffres = saisie.replace(/\D/g, "").slice(0, 8);
  const efface = valeur.length < precedent.length;
  const jour = chiffres.slice(0, 2);
  const mois = chiffres.slice(2, 4);
  const annee = chiffres.slice(4);
  let sortie = jour;
  if (chiffres.length > 2 || (chiffres.length === 2 && !efface)) sortie += "/";
  sortie += mois;
  if (chiffres.length > 4 || (chiffres.length === 4 && !efface)) sortie += "/";
  sortie += annee;
  return sortie;
}

/** Ce que la frappe a inséré dans `precedent`, où que soit le curseur ; la valeur
 *  entière quand `precedent` n'y est plus (collage par-dessus la sélection). */
function ceQuiVientDEtreTape(valeur: string, precedent: string): string {
  let prefixe = 0;
  while (prefixe < precedent.length && valeur[prefixe] === precedent[prefixe]) prefixe += 1;
  const insere = valeur.slice(prefixe, valeur.length - (precedent.length - prefixe));
  const resteIntact = valeur.slice(prefixe + insere.length) === precedent.slice(prefixe);
  return resteIntact ? insere : valeur;
}
