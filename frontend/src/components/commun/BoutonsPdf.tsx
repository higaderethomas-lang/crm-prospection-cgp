/**
 * Les boutons qui sortent un document PDF, écrits une fois pour tout le
 * produit.
 *
 * **La règle** : un même nom et une même icône partout. Donc : `FileDown`,
 * bouton à contour, et **le libellé est le document, pas l'action** - on
 * télécharge une fiche, on n'exporte pas un écran. Plus de mention « (PDF) »,
 * l'icône le dit déjà.
 *
 * **Dans `commun/`** : plusieurs écrans les utilisent, et `commun/` est le
 * socle dont les modules métier dépendent, jamais l'inverse.
 */
import { Button } from "@/components/ui/button";
import { FileDown, Loader2 } from "lucide-react";

type TaillePdf = "sm" | "default";

/**
 * L'icône, à la taille du bouton. Une seule définition : c'est elle qui dit
 * « ceci sort un document », et deux tailles d'icône pour un même geste se
 * voient quand les boutons se côtoient.
 *
 * **Elle tourne pendant le rendu.** Les boutons se ferment pendant la
 * génération ; sans changer ni de libellé ni d'icône, le motif de la
 * fermeture ne serait dit que par l'infobulle, qu'il faut survoler. Un rendu
 * prend 650 ms en conditions normales et
 * plusieurs secondes sur un document chargé - un bouton fermé, muet et immobile
 * se lit comme un bouton cassé, et le conseiller reclique.
 *
 * **Le libellé, lui, ne bouge pas** : c'est le document, jamais l'action.
 * Le spinner dit l'attente, le mot dit ce qui sort.
 */
function Icone({ size, enCours }: { size: TaillePdf; enCours?: boolean }) {
  const classe = size === "sm" ? "h-3.5 w-3.5 mr-1.5" : "h-4 w-4 mr-2";
  if (enCours) return <Loader2 className={`${classe} animate-spin`} aria-hidden="true" />;
  return <FileDown className={classe} aria-hidden="true" />;
}

interface ProprietesBoutonPdf {
  onClick: () => void;
  disabled?: boolean;
  size?: TaillePdf;
  /** Le document est en train de se rendre : le bouton tourne et reste fermé.
   *  `aria-busy` porte la même chose pour un lecteur d'écran, que ni l'icône ni
   *  l'infobulle n'atteignent. */
  enCours?: boolean;
}

/**
 * Le bouton d'un document. Les boutons du CRM n'ont pas de nom fixe (le
 * titre d'un document réglementaire est celui de la carte) : le libellé se
 * passe à l'appel.
 *
 * Le libellé passé ici nomme le **document**, jamais l'action - « Questionnaire »
 * et non « Télécharger le PDF ». L'icône dit déjà qu'un fichier sort.
 */
export function BoutonPdf({
  libelle, onClick, disabled, size = "sm", enCours, nomAccessible,
}: ProprietesBoutonPdf & {
  libelle: string;
  /** LE NOM POUR UN LECTEUR D'ÉCRAN quand plusieurs de ces boutons se
   *  côtoient : une carte peut en porter deux, un par
   *  document, tous deux libellés « Télécharger » - le mot voulu à l'oeil
   *  (« le même verbe pour la même action partout »), mais deux cibles
   *  indiscernables pour qui ne voit pas la ligne qui les entoure. */
  nomAccessible?: string;
}) {
  return (
    <Button
      variant="outline"
      size={size}
      onClick={onClick}
      disabled={disabled || enCours}
      aria-busy={enCours ? true : undefined}
      aria-label={nomAccessible}
    >
      <Icone size={size} enCours={enCours} />
      <span className="truncate">{libelle}</span>
    </Button>
  );
}
