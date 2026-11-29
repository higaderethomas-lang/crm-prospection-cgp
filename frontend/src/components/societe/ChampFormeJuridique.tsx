/**
 * La forme juridique d'une société : un MENU, et un champ libre derrière
 * « Autre » (pas de saisie libre là où un menu déroulant couvre les
 * valeurs, pas de `<datalist>` qui laisserait tout taper).
 *
 * Menu vide tant que rien n'est choisi, sans texte de remplacement,
 * champ libre vierge.
 *
 * RIEN N'EST RÉÉCRIT À LA LECTURE : une valeur hors liste (« SELARL »,
 * « SCI », saisie libre d'avant) se lit « Autre » et son texte, et reste en
 * base telle quelle tant que le conseiller n'y touche pas. Le calcul est dans
 * `lib/forme-juridique.ts`. Le mot « Autre » ne se stocke pas : choisi sans
 * texte, la case reste vide.
 *
 * Trois points de montage : la carte de la société et le tableau de synthèse
 * (Patrimoine professionnel), la qualification du bilan société. `compact` :
 * le tableau, en 28 px.
 */
import { useState } from "react";

import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { FORME_JURIDIQUE_AUTRE, FORMES_JURIDIQUES_SOCIETE } from "@/components/societe/donnees";
import { lireFormeJuridique } from "@/lib/forme-juridique";

export function ChampFormeJuridique({
  value, onChange, nom, compact = false,
}: {
  value: string | undefined;
  /** La valeur à stocker : la forme choisie, le texte libre, ou « Autre ». */
  onChange: (forme: string) => void;
  /** Le nom de la société, pour nommer les deux contrôles hors d'un libellé
   *  (tableau de synthèse). Sans lui, le menu prend le libellé englobant. */
  nom?: string;
  compact?: boolean;
}) {
  /* Le champ libre reste ouvert dès qu'on choisit « Autre » ou qu'on y
     tape : saisir « SA », « EIRL » ou « SAS à capital variable » ne bascule
     pas le menu sur SA ou EI sous les doigts, valeur rechargée comprise. */
  const [autreOuvert, setAutreOuvert] = useState(false);
  const lue = lireFormeJuridique(value, autreOuvert);
  const choisir = (choix: string) => {
    setAutreOuvert(choix === FORME_JURIDIQUE_AUTRE);
    /* « Autre » ouvre un champ vierge : la forme d'avant ne devient pas un
       texte libre, et le mot « Autre » ne se stocke pas. */
    onChange(choix === FORME_JURIDIQUE_AUTRE ? "" : choix);
  };
  const taille = compact ? "h-7 text-xs md:text-xs" : "h-9 text-sm";
  return (
    <div className={compact ? "space-y-1.5" : "space-y-2"}>
      <Select value={lue.choix} onValueChange={choisir}>
        <SelectTrigger
          className={`${taille} ${compact ? "w-36" : ""}`}
          aria-label={nom ? `Forme juridique de ${nom}` : undefined}
        >
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {FORMES_JURIDIQUES_SOCIETE.map((forme) => (
            <SelectItem key={forme} value={forme}>{forme}</SelectItem>
          ))}
          <SelectItem value={FORME_JURIDIQUE_AUTRE}>{FORME_JURIDIQUE_AUTRE}</SelectItem>
        </SelectContent>
      </Select>
      {lue.precision !== null && (
        <Input
          value={lue.precision}
          onFocus={() => setAutreOuvert(true)}
          onChange={(e) => { setAutreOuvert(true); onChange(e.target.value); }}
          aria-label={nom ? `Autre forme juridique de ${nom}` : "Autre forme juridique"}
          className={`${taille} ${compact ? "w-36" : ""}`}
        />
      )}
    </div>
  );
}
