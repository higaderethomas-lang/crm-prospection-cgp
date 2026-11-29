/**
 * L'en-tête d'un des deux niveaux de conformité de l'onglet Dossier
 * réglementaire : « Conformité client » puis « Conformité produit /
 * souscription ».
 *
 * UN SEUL COMPOSANT POUR LES DEUX : conformité client et conformité produit
 * se présentent de la même façon. Deux traitements différents (le titre dans
 * la bulle pour l'un, à côté pour l'autre) pour deux sections de même rang
 * se ressembleraient de loin sans être identiques.
 *
 * L'arbitrage retenu est « à part » : le titre annonce la section, les
 * bulles portent ce qui se signe. Côté client il y a une bulle (le dossier
 * de la personne), côté produit il y en a une par contrat - le titre de
 * section est le seul endroit où les deux se comparent, donc le seul qui
 * doive être commun. Les faire diverger à nouveau demande de modifier ce
 * fichier, ce qui se voit en revue.
 */
import type { ReactNode } from "react";
import { FolderCheck, type LucideIcon } from "lucide-react";

export function EnTeteConformite({
  titre, icone: Icone = FolderCheck, marque,
}: {
  titre: string;
  /** LA MARQUE D'ÉTAT, tout à droite du titre : un badge « à jour » ou
   *  « à refaire », qui se met à jour automatiquement. Un constat, pas un geste : rien ne se clique
   *  ici, la date se déduit au serveur. */
  marque?: ReactNode;
  /** L'icône du titre. `FolderCheck` par défaut, celle des deux niveaux de
   *  conformité. La rubrique « Questionnaires » porte la
   *  sienne : elle prend ce même en-tête pour se ranger au même rang que
   *  ses voisines, mais elle ne parle pas d'un dossier qui se signe. */
  icone?: LucideIcon;
}) {
  return (
    <h3 className="text-base font-semibold flex items-center gap-2">
      <Icone className="h-5 w-5 text-primary" />
      {titre}
      {/* `ml-auto` et non un `justify-between` : sans marque, le titre ne
          doit pas s'étirer sur toute la largeur de sa section. */}
      {marque && <span className="ml-auto">{marque}</span>}
    </h3>
  );
}
