/**
 * L'ÉTAT D'UNE PIÈCE DE DOSSIER, ÉCRIT UNE SEULE FOIS.
 *
 * Le même état s'écrit partout pareil, avec les mêmes couleurs. Avant, le
 * même fait (signé le 3 septembre) se disait en vert sur le
 * rapport d'adéquation, en beige sur le questionnaire de profil de risque,
 * daté sur une surface et nu sur la suivante, selon le composant qui le
 * rendait. Quatre écritures pour un fait.
 *
 * DEUX FAITS DISTINCTS, DEUX COULEURS, PARTOUT LES MÊMES :
 * - SIGNÉ, en vert : le client a signé, la pièce est opposable.
 * - VALIDÉ, en beige : la pièce est arrêtée côté cabinet, la signature reste
 *   à venir. C'est l'état des documents d'une souscription qui n'est pas
 *   encore partie.
 *
 * `valide` n'est pas un statut de `DocumentGenere` : c'est l'état
 * d'un questionnaire validé par le client et celui d'un document
 * finalisé, deux objets différents qui disent la même chose à l'écran.
 *
 * `a_faire` non plus : c'est la pièce due qui n'existe pas encore (LCB-FT
 * d'affaire, questionnaire de risque). Elle vit ici parce que deux pilules maison la disaient côte à côte
 * dans la même liste, l'une `marque-badge`, l'autre `Badge`.
 */
import { Badge } from "@/components/ui/badge";
import { dateMoyenne } from "@/lib/formats";
import {
  LIBELLES_STATUT_DOCUMENT, type StatutDocumentGenere,
} from "@/lib/api-reglementaire";

export type EtatPiece = StatutDocumentGenere | "valide" | "a_faire";

const LIBELLES: Record<EtatPiece, string> = {
  ...LIBELLES_STATUT_DOCUMENT,
  valide: "Validé",
  a_faire: "À faire",
};

/* Les teintes, jetons de charte et non couleurs en dur : le vert de la
   signature est celui des badges `marque-badge-success`.

   **ET À LA MÊME OPACITÉ QUE LUI.** Le commentaire
   ci-dessus était vrai de la teinte et faux du rendu : les aplats étaient
   posés à `/10` quand `.marque-badge-success` et `.marque-badge-gold` les
   posent à `/0.12`. Deux opacités du même vert de charte, donc deux façons
   d'écrire un badge vert pour un seul fait, la seconde n'existant que par cet écart de
   deux points. L'alpha se pose dans le `hsl()`, comme la classe.

   `finalise` ET `envoye_signature` SONT LA MÊME COULEUR, et elles le sont
   depuis toujours : `--accent` vaut `35 51% 64%`, c'est-à-dire exactement
   `--marque-gold`, en clair comme en sombre. Deux écritures pour un aplat
   identique, donc deux états que rien ne sépare à l'oeil. Écrites pareil
   plutôt que différemment pour rien : les distinguer VRAIMENT est un
   arbitrage de vocabulaire (« Finalisé » ou « Signé »), pas un choix de
   teinte à faire ici. */
const COULEURS: Record<EtatPiece, string> = {
  brouillon: "bg-muted text-muted-foreground",
  finalise: "bg-[hsl(var(--marque-gold)/0.12)] text-[hsl(var(--marque-gold-texte))]",
  envoye_signature: "bg-[hsl(var(--marque-gold)/0.12)] text-[hsl(var(--marque-gold-texte))]",
  signe: "bg-[hsl(var(--marque-success)/0.12)] text-[hsl(var(--marque-success-texte))]",
  refuse: "bg-destructive/10 text-destructive",
  valide: "bg-secondary text-secondary-foreground",
  a_faire: "bg-[hsl(var(--destructive)/0.12)] text-[hsl(var(--marque-destructive-texte))]",
};

export function BadgeEtatDocument({
  etat, date, className = "",
}: {
  etat: EtatPiece;
  /** LA DATE AVEC L'ÉTAT (« Signé le », avec la date). « Signé » seul laissait chercher ailleurs la
   *  première chose qu'un contrôle demande. Absente, le badge garde son mot
   *  seul plutôt que d'inventer un jour. */
  date?: string | null;
  className?: string;
}) {
  /* Tous les appelants CASTENT un statut venu du serveur : un back plus
     récent peut servir un état que ce front ne connaît pas, et
     `LIBELLES[etat]` rendrait un badge vide. Le slug en neutre plutôt qu'un
     silence (même règle que `lcbft.libelles_des_erreurs`). */
  const libelle = LIBELLES[etat];
  if (libelle === undefined) {
    return (
      <Badge
        className={`shrink-0 border-transparent bg-muted text-muted-foreground ${className}`}
      >
        {etat}
        {date ? ` le ${dateMoyenne(date)}` : ""}
      </Badge>
    );
  }
  return (
    <Badge className={`shrink-0 border-transparent ${COULEURS[etat]} ${className}`}>
      {libelle}
      {date ? ` le ${dateMoyenne(date)}` : ""}
    </Badge>
  );
}
