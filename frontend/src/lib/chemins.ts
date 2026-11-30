/**
 * Chemins de navigation vers la fiche d'une personne.
 *
 * Un seul endroit fabrique ces chemins : un lien écrit à la main vers
 * `/prospects/{id}`, route qui n'existe pas, ferait tomber le clic sur le
 * conjoint sur la page « introuvable », alors que la bascule d'une fiche à
 * l'autre est un geste attendu.
 *
 * Un LEAD n'a pas de fiche : il vit dans le drawer de l'onglet Leads du CRM,
 * même destination que le tableau de bord. Le renvoyer sur `/lead/{id}/fiche`
 * serait un second lien mort.
 */

/**
 * La fiche d'une personne MORALE, qui n'est pas celle d'une physique.
 *
 * Seul endroit où ce chemin se fabrique : plusieurs exemplaires finiraient par
 * diverger, et un écran ouvrirait une fiche de personne physique sur une société.
 */
export function cheminSociete(societeId: string): string {
  return `/societe/${societeId}/fiche`;
}

/** Statut de personne tel que le rend l'API : lead, prospect ou
 *  client. Typé large : la valeur vient du serveur, pas d'une enum front.
 *
 *  `nature` PRIME sur le statut : une société est prospect ou cliente
 *  comme une autre personne, mais sa fiche est un écran à part - une morale
 *  n'a ni état civil, ni foyer, ni questionnaire investisseur de
 *  particulier. L'ouvrir sur `/prospect/:id/fiche` montrerait au conseiller un
 *  régime matrimonial et une situation familiale pour une holding.
 *
 *  Optionnel, et c'est voulu : un appelant qui ne connaît pas la nature de sa
 *  ligne (la liste des clients ne la sert pas encore) garde le comportement
 *  d'avant plutôt que de deviner. */
export function cheminFiche(
  statut: string,
  personneId: string,
  nature?: string | null,
): string {
  if (nature === "morale") return cheminSociete(personneId);
  /* LES TROIS STATUTS ONT LEUR FICHE, LEAD COMPRIS.

     Un lead se lit d'ordinaire en modale depuis le CRM. Mais un FOYER est un
     ménage, pas une étape de pipe : dès qu'un lead en est membre, le bilan lui
     est COMMUN et sa fiche doit s'ouvrir, sinon la moitié du foyer est
     inatteignable. La fiche, elle, n'a jamais rien demandé d'autre que
     l'identifiant.

     Le repli reste : un statut vide ou inconnu (une réponse tronquée, une
     donnée d'un back plus récent) ne doit pas fabriquer une adresse. */
  if (statut === "lead" || statut === "prospect") {
    return `/${statut}/${personneId}/fiche`;
  }
  // Pas de fiche client dans ce périmètre : une personne déjà cliente (donnée
  // reprise) s'ouvre sur la fiche prospect, même écran.
  if (statut === "client") {
    return `/prospect/${personneId}/fiche`;
  }
  return "/crm?tab=leads";
}

/**
 * Les écrans d'où l'on OUVRE une fiche, et où son bouton retour ramène.
 *
 * Le bouton retour doit ramener là où l'on a ouvert la fiche. Un simple pas
 * d'HISTORIQUE ne suffit pas : un écran intercalé (fiche -> wizard -> fiche) le
 * ferait retomber sur le wizard, qui renvoie lui-même à la fiche, et ça boucle.
 *
 * La provenance vit donc dans l'URL de la fiche (`?retour=`), pas dans
 * l'historique : elle survit à un rechargement, à un aller-retour par le
 * wizard, et se lit dans le lien. VOCABULAIRE FERMÉ, même doctrine que le
 * `retour=prospect|client` du wizard : une clé, jamais une adresse, pour
 * qu'aucun chemin arbitraire de l'URL ne devienne une navigation.
 */
const ORIGINES_FICHE = {
  leads: { chemin: "/crm?tab=leads", libelle: "aux leads" },
  prospects: { chemin: "/crm?tab=prospects", libelle: "aux prospects" },
  pipe: { chemin: "/crm?tab=pipe", libelle: "au pipe commercial" },
  signatures: { chemin: "/suivi-signatures", libelle: "au suivi des signatures" },
} as const;

export type OrigineFiche = keyof typeof ORIGINES_FICHE;

/** L'écran désigné par une clé de provenance, ou `null` si la clé est absente
 *  ou inconnue (l'appelant retombe alors sur le pas d'historique). */
export function origineFiche(
  cle: string | null | undefined,
): { chemin: string; libelle: string } | null {
  if (!cle) return null;
  return ORIGINES_FICHE[cle as OrigineFiche] ?? null;
}

/**
 * La provenance d'une URL, à REPASSER telle quelle à l'écran suivant.
 *
 * Exemple : on bascule entre la fiche de madame et celle de monsieur, et la
 * flèche retour doit ramener à l'endroit où la fiche a été ouverte (le pipe), pas
 * sur la fiche de l'autre.
 *
 * La cause d'une telle boucle est toujours la même : un écran qui ouvre un autre
 * écran SANS repasser `?retour=`. Le suivant n'a plus de provenance, son bouton
 * retombe sur un pas d'historique, et l'historique ramène à l'écran précédent -
 * donc à la boucle.
 *
 * Cette fonction est le seul endroit où le suffixe se fabrique : elle valide
 * la clé (vocabulaire fermé, jamais un chemin) et rend « » quand il n'y a
 * rien à transmettre. Tout lien inter-fiches doit passer par elle.
 */
export function suffixeProvenance(recherche: string): string {
  const cle = new URLSearchParams(recherche).get("retour");
  return origineFiche(cle) ? `?retour=${cle}` : "";
}

/** Le chemin d'une fiche EN GARDANT d'où l'on vient. Un lead n'a pas de
 *  fiche : `cheminFiche` renvoie déjà vers son onglet, on n'y ajoute rien.
 *
 *  La fiche société finit elle aussi par `/fiche` : elle emporte donc sa
 *  provenance sans un cas de plus ici. */
export function cheminFicheDepuis(
  statut: string,
  personneId: string,
  origine: OrigineFiche,
  nature?: string | null,
): string {
  const chemin = cheminFiche(statut, personneId, nature);
  return chemin.endsWith("/fiche") ? `${chemin}?retour=${origine}` : chemin;
}

/** Réglages, onglet Compte, rubrique « Signature électronique » (le compte
 *  Yousign du cabinet) : où corriger « aucune signature électronique
 *  configurée ». Nomme l'onglet ET la rubrique (garde
 *  `liens-reglages-nomment-leur-onglet`). */
export const LIEN_REGLAGES_YOUSIGN = "/reglages?section=compte&rubrique=signature-electronique";

/** Réglages, onglet Compte, rubrique « Clés API » : où poser la clé Mistral
 *  qui allume l'analyse des rendez-vous et la lecture des pièces. Nomme
 *  l'onglet ET la rubrique (garde `liens-reglages-nomment-leur-onglet`). */
export const LIEN_REGLAGES_IA = "/reglages?section=compte&rubrique=cles-api";
