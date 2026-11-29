/**
 * Noms de famille en majuscules partout (lisibilité, évite la confusion
 * nom/prénom, notamment pour le KYC).
 * Prénom : initiale en majuscule seulement.
 * « Prénom NOM » partout. Le serveur range
 * désormais les personnes physiques sous cette forme (`services/noms.py`,
 * même règle) ; l'affichage la rend aussi aux données d'avant.
 */

/** Rognée, chaque suite de blancs ramenée à une espace. */
function espaces(valeur: string | null | undefined): string {
  return (valeur ?? "").trim().split(/\s+/).filter(Boolean).join(" ");
}

/** Particule en tête du nom, suivie d'un mot (usage français) : liste fermée de, d', du, des. « Le » et « La » font partie du
 * nom. Même expression que `_PARTICULE` de `services/noms.py`. */
const PARTICULE = /^(?:de|du|des) (?=\S)|^d['’](?=\S)/i;

/** NOM en capitales, accents compris (« Lefèvre » -> « LEFÈVRE »). Une
 * particule de tête reste en minuscules s'il y a un mot après (« de bouvier »
 * -> « de BOUVIER », « d'arnaud » -> « d'ARNAUD », « de la fontaine » ->
 * « de LA FONTAINE »). */
export function nomFamille(nom: string | null | undefined): string {
  const valeur = espaces(nom);
  const particule = PARTICULE.exec(valeur)?.[0] ?? "";
  return (
    particule.toLocaleLowerCase("fr-FR") +
    valeur.slice(particule.length).toLocaleUpperCase("fr-FR")
  );
}

/** Prénom avec seule l'initiale de chaque partie en majuscule (« jean-pierre »
 * -> « Jean-Pierre », « MARIE CLAIRE » -> « Marie Claire »). Séparateurs :
 * espace, tiret et apostrophe droite
 * ou typographique (« d'arc » -> « D'Arc »). */
export function prenomAffiche(prenom: string | null | undefined): string {
  return espaces(prenom)
    .split(/([ '’-])/)
    .map((partie) =>
      partie.charAt(0).toLocaleUpperCase("fr-FR") +
      partie.slice(1).toLocaleLowerCase("fr-FR"),
    )
    .join("");
}

export function nomComplet(
  prenom: string | null | undefined,
  nom: string | null | undefined,
): string {
  return [prenomAffiche(prenom), nomFamille(nom)].filter(Boolean).join(" ");
}

/** Le nom du foyer que la racine « foyer » du schéma porte : « Pierre et
 *  Gisèle WEBER » quand le nom est le même, les deux noms complets sinon,
 *  dans l'ordre des membres reçus (l'écran passe l'ordre du foyer,
 *  `membres_foyer`). Jumelle de
 *  `societes_fiche.libelle_foyer` : l'écran disait « Pierre & Gisèle
 *  WEBER », et l'inverse depuis la fiche du conjoint, quand les deux bilans
 *  imprimés disent « Pierre et Gisèle WEBER ». Les listes du CRM nomment
 *  le foyer comme sa fiche, avec cette même fonction. */
export function libelleFoyer(membres: { prenom?: string | null; nom?: string | null }[]): string {
  if (membres.length === 0) return "";
  if (membres.length === 1) return nomComplet(membres[0].prenom, membres[0].nom);
  const noms = new Set(membres.map((m) => nomFamille(m.nom)));
  if (noms.size === 1) {
    const prenoms = membres.map((m) => prenomAffiche(m.prenom)).filter(Boolean).join(" et ");
    return [prenoms, nomFamille(membres[0].nom)].filter(Boolean).join(" ");
  }
  return membres.map((m) => nomComplet(m.prenom, m.nom)).join(" et ");
}

/** Le nom d'une ligne de liste du CRM (prospect, carte du pipe), le même que
 *  le titre de sa fiche : la raison sociale d'une société en
 *  capitales seules (sans règle de particule), le foyer quand la liste
 *  en sert au moins deux membres, la personne seule sinon. */
export function nomDeLigne(ligne: {
  nature?: string | null;
  prenom?: string | null;
  nom?: string | null;
  membres_foyer?: { prenom?: string | null; nom?: string | null }[];
}): string {
  if (ligne.nature === "morale") return (ligne.nom ?? "").toLocaleUpperCase("fr-FR");
  if ((ligne.membres_foyer?.length ?? 0) >= 2) return libelleFoyer(ligne.membres_foyer!);
  return nomComplet(ligne.prenom, ligne.nom);
}

/** Les lettres d'un nom, en majuscules : tirets, espaces et apostrophes
 *  tombent (« FERREIRA-LOPES » -> « FERREIRALOPES »). */
function lettres(valeur: string | null | undefined): string[] {
  return Array.from((valeur ?? "").normalize("NFC"))
    .filter((c) => /\p{L}/u.test(c))
    .map((c) => c.toLocaleUpperCase("fr-FR"));
}

/**
 * Les initiales des conseillers sur les cartes du pipe :
 * initiale du prénom et du nom (« WB »). Deux conseillers qui partagent les
 * mêmes passent TOUS DEUX aux initiales suivies de la deuxième lettre du nom
 * EN MINUSCULE (Jérôme Martin devient « JMa ») : garder
 * « JM » pour l'un laisserait croire qu'il est l'autre. Sans prénom, le nom
 * seul (« SO », « SOr »).
 */
export function initialesConseillers(
  conseillers: { id: string; prenom: string | null; nom: string | null }[],
): Map<string, string> {
  const uniques = new Map(conseillers.map((c) => [c.id, c]));
  const formes = new Map(
    [...uniques].map(([id, c]) => {
      const p = lettres(c.prenom);
      const n = lettres(c.nom);
      const courte = p.length ? p[0] + n.slice(0, 1).join("") : n.slice(0, 2).join("");
      const base = p.length ? [p[0], ...n.slice(0, 1)] : n.slice(0, 2);
      const suivante = (p.length ? n[1] : n[2])?.toLocaleLowerCase("fr-FR") ?? "";
      const longue = base.join("") + suivante;
      return [id, { courte, longue }];
    }),
  );
  const occurrences = new Map<string, number>();
  for (const { courte } of formes.values()) {
    occurrences.set(courte, (occurrences.get(courte) ?? 0) + 1);
  }
  return new Map(
    [...formes].map(([id, f]) => [id, (occurrences.get(f.courte) ?? 0) > 1 ? f.longue : f.courte]),
  );
}

/**
 * « Prénom NOM » (`nom_affichage` du serveur) recoupé en prénom et nom : le
 * nom est la suite de mots en majuscules qui termine la chaîne. Tout en
 * majuscules, le premier mot reste le prénom. Sert le repli quand le
 * conseiller d'une carte manque au référentiel.
 */
export function decouperNomAffiche(valeur: string): { prenom: string; nom: string } {
  const mots = valeur.trim().split(/\s+/).filter(Boolean);
  // « d'ARNAUD » est un mot du nom, sa particule en minuscules.
  const enMajuscules = (m: string) => {
    const sansParticule = m.replace(/^d['’](?=\p{L})/u, "");
    return /\p{L}/u.test(sansParticule) && sansParticule === sansParticule.toLocaleUpperCase("fr-FR");
  };
  let debutNom = mots.length;
  while (debutNom > 0 && enMajuscules(mots[debutNom - 1])) debutNom -= 1;
  if (debutNom === 0 && mots.length > 1) debutNom = 1;
  // « de BOUVIER » : la particule de tête appartient au nom.
  if (debutNom > 0 && debutNom < mots.length && ["de", "du", "des"].includes(mots[debutNom - 1])) {
    debutNom -= 1;
  }
  return { prenom: mots.slice(0, debutNom).join(" "), nom: mots.slice(debutNom).join(" ") };
}

const VOYELLES = "aàâäeéèêëiîïoôöuùûüœæ";
/** Le h ASPIRÉ, par liste explicite : le h est muet par défaut (« d'Hélène »,
 *  « d'Hugo »). Même liste que `_H_ASPIRES` de `rapports/formats.py`. */
const H_ASPIRES: ReadonlySet<string> = new Set(["harry", "howard", "hans", "hugues"]);

/** « de » ou « d' » devant un nom (« fiche d'Emma ROUSSEL »). Élision devant une voyelle, œ ou æ ; devant un y
 * suivi d'une consonne (« d'Yves », mais « de Yannick ») ; devant un h muet,
 * hors de `H_ASPIRES`. Même règle côté serveur. */
export function prepositionDe(nom: string): "de " | "d'" {
  const n = nom.trim();
  const initiale = n.charAt(0).toLocaleLowerCase("fr-FR");
  if (VOYELLES.includes(initiale) && initiale !== "") return "d'";
  if (initiale === "y") {
    const suivante = n.charAt(1).toLocaleLowerCase("fr-FR");
    return suivante !== "" && !`${VOYELLES}y`.includes(suivante) ? "d'" : "de ";
  }
  if (initiale === "h") {
    const mot = n.replace(/-/g, " ").split(/\s+/)[0].toLocaleLowerCase("fr-FR");
    return H_ASPIRES.has(mot) ? "de " : "d'";
  }
  return "de ";
}

/** « de Pierre MARTIN », « d'Eileen RENAUD ». */
export function deNom(nom: string): string {
  return `${prepositionDe(nom)}${nom.trim()}`;
}

/** Deux noms de famille désignent-ils le même nom ? Comparaison NORMALISÉE
 * (casse, accents, espaces) : « Dupont » et « DUPONT » sont le même
 * nom, et le stockage est verbatim (saisie libre, imports, portail).
 *
 * Sert au titre d'une fiche de couple (`nomAffiche`) : coller le prénom du
 * conjoint au nom de la personne 1 RENOMME quelqu'un quand les deux noms
 * diffèrent, ce qui est bien pire qu'un titre long (« Marie & Jean DUPONT »
 * pour un conjoint Jean MARTIN).
 * Un nom vide n'est pas un nom différent : c'est un nom inconnu, il ne dit
 * rien et ne doit rien casser. */
export function memeNomDeFamille(
  un: string | null | undefined,
  autre: string | null | undefined,
): boolean {
  const normalise = (valeur: string | null | undefined) =>
    (valeur ?? "")
      .toLocaleLowerCase("fr-FR")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  const gauche = normalise(un);
  const droite = normalise(autre);
  return gauche === "" || droite === "" || gauche === droite;
}

/** Même règle pour un « Prénom Nom » déjà joint en une seule chaîne (les
 * `conseiller_nom` servis par l'API) : le premier mot est le prénom, tout le
 * reste est le nom et passe en majuscules. Un seul mot reste tel quel :
 * impossible d'y séparer prénom et nom. */
export function nomCompletDepuisChaine(
  nomComplet: string | null | undefined,
): string {
  const chaine = (nomComplet ?? "").trim();
  const espace = chaine.indexOf(" ");
  if (espace === -1) return chaine;
  return `${prenomAffiche(chaine.slice(0, espace))} ${nomFamille(chaine.slice(espace + 1))}`;
}
