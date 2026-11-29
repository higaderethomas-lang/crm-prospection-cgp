/**
 * Un dossier du Drive : un bloc titré, compté, repliable.
 *
 * Une liste plate mélangerait tout. Trois dossiers structurent le Drive,
 * comme un
 * explorateur de fichiers : les pièces du client, sa réglementation, celle
 * de ses produits. Ce composant est le dossier lui-même ; ce qu'il
 * contient appartient à qui le pose.
 *
 * REPLIÉ par défaut : les dossiers Pièces du dossier client, réglementation
 * client et réglementation produit sont repliés, et il faut cliquer pour
 * déposer.
 *
 * L'inverse (tout déplié, pour que le contrôleur voie tout sans cliquer)
 * coûterait trois listes dépliées d'un coup et, surtout, un dépôt de fichier offert
 * en permanence sur un écran qu'on ouvre le plus souvent pour LIRE. Un
 * dossier se choisit avant de s'ouvrir ; le compte reste sur l'onglet
 * replié, donc rien ne se cache : on sait ce qu'il y a dedans sans
 * l'ouvrir, et le jour du contrôle on ouvre celui qu'on vient chercher.
 *
 * Ce qui se pose en `enTete` reste visible REPLIÉ : un appel à agir n'est
 * pas du contenu, et le replier reviendrait à le taire.
 *
 * Même patron de repli que la mission du dossier réglementaire
 * (`aria-expanded`, chevron qui tourne).
 */
import { useState, type ReactNode } from "react";
import { ChevronDown, Folder } from "lucide-react";

export function DossierDrive({ titre, nombre, enTete, children }: {
  titre: string;
  /** Nombre d'éléments, absent tant qu'on ne le sait pas (chargement). */
  nombre?: number;
  /** Ligne sous le titre, visible même replié : un appel à agir (les
   *  propositions à trancher) ne se cache pas avec le contenu. Rendu tel
   *  quel, sans retrait ajouté : c'est à elle de le porter, pour qu'un
   *  en-tête qui rend `null` ne laisse aucun espace vide. */
  enTete?: ReactNode;
  children: ReactNode;
}) {
  const [deplie, setDeplie] = useState(false);

  return (
    <section className="rounded-lg border">
      <button
        type="button"
        onClick={() => setDeplie((ouvert) => !ouvert)}
        aria-expanded={deplie}
        className="flex w-full items-center justify-between gap-2 p-3 text-left"
      >
        <span className="flex items-center gap-2 text-sm font-medium">
          <Folder className="h-4 w-4 text-accent" />
          {titre}
          {/* Un dossier vide ne porte pas « 0 ». */}
          {nombre !== undefined && nombre > 0 && (
            <span className="text-xs font-normal text-muted-foreground">
              {nombre}
            </span>
          )}
        </span>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-muted-foreground transition-transform ${deplie ? "rotate-180" : ""}`}
        />
      </button>
      {enTete}
      {deplie && <div className="space-y-3 px-3 pb-3">{children}</div>}
    </section>
  );
}
