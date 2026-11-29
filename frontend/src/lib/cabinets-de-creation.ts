/**
 * Les cabinets où l'on peut CRÉER un dossier pour un conseiller donné.
 *
 * Les trois modales de création (lead, prospect, import) proposaient tout
 * cabinet VISIBLE : le responsable conformité du cabinet A, titulaire du
 * cabinet B, se voyait offrir A en premier et prenait 403 en validant. Le
 * serveur sert, cabinet par cabinet, ce que sa garde accepterait
 * (`ecriture` de `/referentiel/cabinets`) ; l'écran ne fait que le lire.
 */
import type { ReferentielCabinet, ReferentielConseiller } from "@/lib/api-types";

/**
 * Le menu de cabinets d'une création. Un cabinet reste proposé si :
 * - l'utilisateur l'écrit en entier (`cabinet`), ou y écrit son portefeuille
 *   (`portefeuille`) et le dossier est à lui ou à personne ;
 * - le conseiller choisi y est rattaché (sinon 403 ou 409 au serveur).
 * `ecriture` absent (back plus ancien) : le cabinet reste, le serveur tranche.
 */
export function cabinetsDeCreation(
  cabinets: ReferentielCabinet[],
  conseillerId: string,
  moiId: string,
  conseillers: ReferentielConseiller[],
): ReferentielCabinet[] {
  const cabinetsDuConseiller = conseillerId
    ? conseillers.find((c) => c.id === conseillerId)?.cabinet_ids
    : undefined;
  return cabinets.filter((c) => {
    if (c.ecriture === null) return false;
    if (c.ecriture === "portefeuille" && conseillerId && conseillerId !== moiId) return false;
    // Une liste vide ne dit rien (le référentiel sert toujours au moins un
    // cabinet par conseiller) : le serveur tranche.
    return !cabinetsDuConseiller?.length || cabinetsDuConseiller.includes(c.id);
  });
}

/**
 * Le menu de conseillers d'une création :
 * ceux pour qui au moins un cabinet du menu s'ouvre. Le conseiller qui
 * cumule la conformité lit tout son cabinet (`portefeuille` en écriture) :
 * il ne s'y voit proposer que lui-même, comme celui qui est borné à son
 * portefeuille. Référentiel des cabinets ou `/moi` pas encore là : rien
 * n'est retiré, le serveur tranche.
 */
export function conseillersDeCreation(
  conseillers: ReferentielConseiller[],
  cabinets: ReferentielCabinet[],
  moiId: string,
): ReferentielConseiller[] {
  if (cabinets.length === 0 || !moiId) return conseillers;
  return conseillers.filter(
    (c) => cabinetsDeCreation(cabinets, c.id, moiId, conseillers).length > 0,
  );
}

/** Le cabinet retenu : celui que l'utilisateur a choisi s'il est encore
 *  proposé, sinon le premier proposé (un seul possible = présélectionné). */
export function cabinetRetenu(possibles: ReferentielCabinet[], choisi: string): string {
  return possibles.some((c) => c.id === choisi) ? choisi : possibles[0]?.id ?? "";
}
