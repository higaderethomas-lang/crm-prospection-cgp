import * as React from "react";
import { Input } from "@/components/ui/input";
import { dateNaissanceIso, saisieDateEnCours } from "@/lib/date-locale";
import { cn } from "@/lib/utils";

type Props = Omit<React.ComponentProps<typeof Input>, "onChange" | "value" | "type"> & {
  value: string;
  onChange: (valeur: string) => void;
};

/** « AAAA-MM-JJ » vers « JJ/MM/AAAA » ; toute autre valeur telle quelle. */
function enJjMmAaaa(valeur: string): string {
  const iso = /^(\d{4})-(\d{2})-(\d{2})$/.exec(valeur);
  return iso ? `${iso[3]}/${iso[2]}/${iso[1]}` : valeur;
}

/** Champ de date JJ/MM/AAAA dont les barres obliques se posent pendant la
 *  saisie. Même `Input` que partout : seule la frappe est reformée. */
export function ChampDate({ value, onChange, placeholder = "JJ/MM/AAAA", ...reste }: Props) {
  /* Une date d'avant stockée en ISO s'affiche en JJ/MM/AAAA : la frappe ne la détruit pas. */
  const affichee = enJjMmAaaa(value);
  return (
    <Input
      {...reste} inputMode="numeric" autoComplete="off" placeholder={placeholder} value={affichee}
      onChange={(e) => onChange(saisieDateEnCours(e.target.value, affichee))}
    />
  );
}

type PropsIso = Omit<Props, "min" | "max"> & {
  /** Bornes ISO comprises, comme celles d'un `<input type="date">`. */
  min?: string;
  max?: string;
};

/**
 * Un seul champ de date dans l'outil, plus de
 * calendrier du navigateur. Le même champ JJ/MM/AAAA que `ChampDate`, pour une
 * date STOCKÉE EN ISO (« AAAA-MM-JJ ») : le format stocké ne change pas.
 *
 * Même contrat que l'`<input type="date">` qu'il remplace : la valeur rendue
 * est une date ISO réelle ou « » (saisie en cours, date impossible : elle se
 * signale, `aria-invalid` et bord rouge, et ne part pas ; une saisie laissée
 * incomplète se signale en quittant le champ). Hors des bornes
 * (`min`, `max`), la date part, comme une date tapée dans le champ natif, et se
 * signale : l'appelant garde ses propres refus et leurs messages. Un collage ISO
 * (« 2026-08-20 ») est lu.
 */
export function ChampDateIso({
  value: valeurRecue, onChange, placeholder = "JJ/MM/AAAA", min, max, className, "aria-invalid": refusee, onBlur, ...reste
}: PropsIso) {
  /* Une valeur absente (`null` venu de l'API) vaut « », comme au champ natif. */
  const value = valeurRecue ?? "";
  const [saisie, setSaisie] = React.useState(() => enJjMmAaaa(value));
  /* La dernière valeur connue des deux côtés : une valeur nouvelle venue de
     l'appelant (fiche rechargée, effacement) remplace la saisie ; celle que le
     champ vient de rendre, non (la saisie en cours vaut « » pour l'appelant). */
  const [suivie, setSuivie] = React.useState(value);
  if (value !== suivie) {
    setSuivie(value);
    setSaisie(enJjMmAaaa(value));
  }

  const retenue = (texte: string): string => (texte.length < 10 ? "" : dateNaissanceIso(texte) ?? "");
  /* Une saisie laissée incomplète ne part pas : elle se signale dès qu'on quitte le champ. */
  const [quitte, setQuitte] = React.useState(false);
  const iso = retenue(saisie);
  const invalide = (saisie.length === 10 && (iso === "" || (!!min && iso < min) || (!!max && iso > max)))
    || (quitte && saisie.length > 0 && saisie.length < 10);

  return (
    <Input
      {...reste} min={min} max={max} inputMode="numeric" autoComplete="off" maxLength={10} placeholder={placeholder} value={saisie}
      aria-invalid={invalide || refusee || undefined}
      className={cn(invalide && "border-destructive focus-visible:ring-destructive", className)}
      onBlur={(e) => { setQuitte(true); onBlur?.(e); }}
      onChange={(e) => {
        setQuitte(false);
        const brute = e.target.value;
        const collee = /^\d{4}-\d{1,2}-\d{1,2}$/.test(brute.trim()) ? dateNaissanceIso(brute) : undefined;
        const texte = collee ? enJjMmAaaa(collee) : saisieDateEnCours(brute, saisie);
        setSaisie(texte);
        const nouvelle = retenue(texte);
        if (nouvelle !== suivie) {
          setSuivie(nouvelle);
          onChange(nouvelle);
        }
      }}
    />
  );
}
