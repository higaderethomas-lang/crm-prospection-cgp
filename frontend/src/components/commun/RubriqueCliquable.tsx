/**
 * UNE RUBRIQUE SE CLIQUE EN ENTIER, ET SES BOUTONS PASSENT PAR-DESSUS.
 *
 * Règle générale : toute la rubrique est cliquable et ouvre ce qu'il faut
 * ouvrir ; un bouton posé dessus (télécharger) fait son propre geste. Partout.
 *
 * **Le défaut qu'elle évite** : une ligne de document qui n'offre qu'une
 * cible étroite - le texte seul, parfois un chevron - au milieu d'une bande
 * de 44 px. Le conseiller vise la ligne et clique dans le vide, sans rien
 * pour lui dire qu'il a manqué quelque chose.
 *
 * **Comment**, et pourquoi pas autrement :
 *
 * - un bouton en `absolute inset-0` couvre la rubrique et porte le geste
 *   d'ouverture. C'est un vrai `<button>` : il prend le focus, réagit à
 *   Entrée et à Espace, et porte son nom accessible ;
 * - le contenu passe au-dessus en `pointer-events-none`, ce qui laisse le
 *   clic le TRAVERSER jusqu'au bouton de fond ;
 * - les éléments interagissables du contenu (`button`, `a`, `input`,
 *   `select`, et tout ce qui porte `data-interactif`) le réactivent pour
 *   eux-mêmes. Un clic sur « Télécharger » télécharge, et ne fait rien
 *   d'autre.
 *
 * IMBRIQUER UN BOUTON DANS UN BOUTON serait le chemin évident et il est
 * interdit : le HTML ne l'admet pas, React le signale, et les navigateurs
 * rendent alors le bouton intérieur inatteignable. La superposition est ce
 * qui permet d'avoir les deux.
 */
import type { ReactNode } from "react";

export function RubriqueCliquable({
  onOuvrir, libelleOuvrir, className, children,
}: {
  /** Ce que le clic sur la rubrique ouvre. ABSENT, la rubrique n'est pas
   *  un bouton : « Non produit » se lirait comme une ligne cliquable qui ne
   *  fait rien. Même gabarit, sans geste. */
  onOuvrir?: () => void;
  /** Le nom accessible du geste : « Ouvrir le LCB-FT du client ». Il
   *  nomme la DESTINATION, pas le contenu, qui est déjà lu juste après. */
  libelleOuvrir: string;
  /** La mise en page de la rubrique : bordure, hauteur, espacements. Les
   *  listes de documents n'ont pas toutes le même gabarit. */
  className?: string;
  children: ReactNode;
}) {
  return (
    <div className={`${onOuvrir ? "rubrique-cliquable " : ""}relative ${className ?? ""}`}>
      {/* Le fond cliquable. `rounded-[inherit]` : l'anneau de focus épouse la
          rubrique plutôt que d'en déborder aux angles. */}
      {/* AUCUN FOND AU SURVOL : comme pour le DER et le bilan patrimonial,
          le nom se souligne au survol, et toute la zone se clique.

          Un fond `bg-muted/50` peindrait un bandeau ivoire sur toute la ligne -
          la couleur de la charte, mais sur une surface que rien ne délimite
          à l'oeil : ça se lirait comme un état, pas comme un survol. Le
          soulignement du nom, lui, dit exactement ce qu'un clic ferait, et
          c'est ce que le DER et le bilan font déjà (`hover:underline` sur leur
          titre). La règle vit en CSS, une fois, plutôt que dans chaque
          appelant : `.rubrique-cliquable:hover .rubrique-nom`. */}
      {onOuvrir && <button
        type="button"
        aria-label={libelleOuvrir}
        onClick={onOuvrir}
        /* `cursor-pointer` EXPLICITE : un `<button>` rend `cursor: default`
           dans tous les navigateurs, et Tailwind ne le change pas. Sans lui,
           rien n'inviterait au clic AVANT d'avoir survolé le nom - et le fond
           cliquable couvre toute la bande, y compris là où il n'y a pas de
           texte à souligner. */
        className="absolute inset-0 cursor-pointer rounded-[inherit] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-1"
      />}
      {/* `flex-wrap` : à 390 px, le badge et les boutons gardent leur largeur
          et pousseraient le nom à zéro, « Télécharger » sortirait de l'écran.
          La rangée passe à la ligne
          plutôt que de déborder. */}
      <div className="pointer-events-none relative flex w-full flex-wrap items-center justify-between gap-x-3 gap-y-2 [&_a]:pointer-events-auto [&_button]:pointer-events-auto [&_input]:pointer-events-auto [&_select]:pointer-events-auto [&_[data-interactif]]:pointer-events-auto">
        {children}
      </div>
    </div>
  );
}
