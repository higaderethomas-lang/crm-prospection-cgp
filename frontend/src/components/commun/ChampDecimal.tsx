/**
 * Un nombre décimal saisi à la française, là où l'écran posait un
 * `<input type="number">`.
 *
 * Le champ numérique HTML jette la virgule sous un clavier français : « 2,5 »
 * y devient 25, « 0,85 » 85, « 12,5 » 125. Ce composant ferme le défaut pour
 * les taux et montants de l'application, avec
 * l'interface du champ qu'il remplace :
 *
 * - **virgule ET point** valent séparateur décimal, et le parent reçoit le
 *   texte normalisé au point (`"2.5"`) : son `Number(...)` ou son `+v` d'hier
 *   lit juste, sans autre changement ;
 * - **la frappe vit telle quelle tant qu'on édite** (« 2, » reste « 2, »),
 *   sans quoi la virgule disparaîtrait au rendu suivant ;
 * - **au repos, la valeur s'écrit à la française** (« 2,5 »).
 *
 * Il ne borne rien et ne refuse rien : les bornes et leurs messages restent
 * ceux de l'écran qui l'emploie, comme avant.
 */
import { useState } from "react";

import { Input } from "@/components/ui/input";
import { nombreSansMilliers } from "@/lib/formats";

/** Le texte que le parent reçoit : sans espaces ni milliers ponctuels
 *  (« 1.000.000 », « 1.234,56 », même lecture que `montantEnNombre`), virgule
 *  changée en point. Vide quand la frappe ne se lit pas encore comme un nombre
 *  (« - », « , »), ce que rendait le champ numérique. */
function decimalNormalise(texte: string): string {
  const lu = nombreSansMilliers(texte.replace(/[\s\u00a0\u202f]/g, "")).replace(",", ".");
  return lu === "" || Number.isNaN(Number(lu)) ? "" : lu;
}

/** Ce que le champ montre au repos : la valeur du parent, à la française. */
function affiche(valeur: string | number | null | undefined): string {
  if (valeur == null || valeur === "") return "";
  if (typeof valeur === "number" && !Number.isFinite(valeur)) return "";
  return String(valeur).replace(".", ",");
}

export default function ChampDecimal({
  value,
  onChange,
  onBlur,
  ...props
}: Omit<React.ComponentProps<typeof Input>, "type" | "value" | "onChange"> & {
  value: string | number | null | undefined;
  /** Le texte normalisé au point, vide quand la case est vide. */
  onChange: (texte: string) => void;
}) {
  const [saisie, setSaisie] = useState<string | null>(null);
  return (
    <Input
      {...props}
      type="text"
      inputMode="decimal"
      value={saisie ?? affiche(value)}
      onChange={(e) => {
        // Ce que le champ numérique laissait taper, et rien d'autre : une
        // lettre n'y entrait pas, elle n'entre pas davantage ici.
        const texte = e.target.value.replace(/[^\d.,\-\s\u00a0\u202f]/g, "");
        setSaisie(texte);
        onChange(decimalNormalise(texte));
      }}
      onBlur={(e) => {
        setSaisie(null);
        onBlur?.(e);
      }}
    />
  );
}
