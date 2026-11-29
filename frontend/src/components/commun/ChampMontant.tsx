/**
 * La case d'un montant du bilan, partout où on en saisit un.
 *
 * Une case qui rendrait la frappe brute (« 500000 », « 76000 ») serait la
 * seule du produit à ne pas grouper les milliers, quand la tuile au-dessus affiche
 * « 576K€ » et les totaux « 500 000 € ». Un
 * montant collé se compte au lieu de se lire, et une erreur d'un facteur dix
 * ne saute pas aux yeux.
 *
 * Le parti pris :
 * - la case **montre** le montant groupé (`montantGroupe`), elle **stocke** des
 *   chiffres nus : le bilan garde exactement ce qu'il gardait, l'espace est un
 *   fait d'affichage et n'entre ni en base ni dans les totaux ;
 * - le **curseur reste où il est** : sans ça, la moindre correction au milieu
 *   d'un montant renvoie le curseur en fin de case à chaque regroupement ;
 * - un **retour arrière sur un séparateur** efface le chiffre d'avant, sinon
 *   le regroupement le réécrit aussitôt et la touche paraît morte ;
 * - une **saisie qui n'est pas un nombre** est rendue mot pour mot : on
 *   n'abîme jamais ce qu'on ne sait pas grouper.
 *
 * `type="text"` et non `number` : le champ numérique refuse la virgule du
 * clavier français, change la valeur à la molette et n'accepte pas un
 * séparateur de milliers (même raison que `commun/ChampPoids`).
 */
import { useId, useLayoutEffect, useRef, useState } from "react";

import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import {
  montantAmbigu, montantEnNombre, montantGroupe, montantSaisi, montantSansMilliers,
} from "@/lib/formats";

/** Ce que devient un montant après une frappe : la valeur à stocker, et le
 *  nombre de caractères SIGNIFIANTS qui précèdent le curseur (séparateurs
 *  exclus) - de quoi le replacer une fois le montant regroupé.
 *
 *  Exporté pour être vérifié seul : le curseur au milieu d'une case ne se
 *  simule pas fidèlement en test (jsdom le repousse en fin de champ à chaque
 *  écriture de `value`), et c'est là que les cases groupées se cassent. */
export function frappeMontant(
  saisi: string,
  caret: number,
  valeur: string,
  /** Le sens de la dernière suppression : « avant » pour un retour arrière,
   *  « apres » pour la touche Suppr. Les deux produisent la même frappe quand
   *  elles mangent un séparateur, et visent pourtant deux chiffres opposés. */
  sens: "avant" | "apres" = "avant",
): { valeur: string; avant: number } {
  const avant = montantSaisi(saisi.slice(0, caret));
  const apres = montantSaisi(saisi.slice(caret));
  // Un montant, ou une frappe en cours de l'être (« 1250, » pendant qu'on
  // tape les centimes), ses milliers ponctuels retirés (« 1.234,56 »).
  // Le vide en fait partie : une case qu'on efface est vide.
  const brut = `${avant}${apres}`;
  const nombre = montantSansMilliers(brut);
  if (nombre === null) return { valeur: saisi, avant: avant.length };
  if (nombre !== brut) {
    // Le séparateur de milliers retiré ne compte plus avant le curseur.
    const millier = nombre.split(".").length !== brut.split(".").length ? "." : ",";
    return { valeur: nombre, avant: avant.split(millier).join("").length };
  }
  if (nombre === valeur && saisi.length < montantGroupe(valeur).length) {
    // Rien n'a changé côté chiffres alors que la case a raccourci : la touche
    // a mangé un séparateur. C'est le chiffre visé par la touche qui part.
    if (sens === "apres") {
      return { valeur: `${avant}${apres.slice(1)}`, avant: avant.length };
    }
    const raccourci = avant.slice(0, -1);
    return { valeur: `${raccourci}${apres}`, avant: raccourci.length };
  }
  return { valeur: nombre, avant: avant.length };
}

/** L'index qui suit les `n` premiers caractères signifiants d'un montant
 *  affiché : là où le curseur doit revenir après le regroupement. */
function positionApres(affiche: string, n: number): number {
  let restants = n;
  for (let i = 0; i < affiche.length; i += 1) {
    if (restants === 0) return i;
    if (montantSaisi(affiche[i]) !== "") restants -= 1;
  }
  return affiche.length;
}

/** Les classes qui placent la case dans sa ligne (largeur, grille, flex) :
 *  avec une unité, elles passent au cadre qui porte la case et son unité,
 *  sinon une case `w-36` laisserait son « € » au bout d'un cadre pleine
 *  largeur. */
const PLACEMENT = /^(?:[\w[\]-]+:)*(?:w-|min-w-|max-w-|flex-|basis-|shrink|grow|col-span-|col-start-|self-|order-)/;

/** Montants avec espace des milliers et symbole €, partout (champs,
 *  bandeau, graphiques). L'unité est écrite
 *  DANS la case, à droite, et reste lisible une fois la case remplie (un
 *  « placeholder » s'efface à la première frappe). Elle n'entre jamais dans
 *  la valeur : la case stocke toujours des chiffres nus.
 *
 *  Sans `unite` explicite : un placeholder d'unité (« €/mois », « €/an »)
 *  devient l'unité, et le « € » d'un placeholder (« € », « 1 234 € » d'une
 *  valeur proposée) s'efface, déjà dit par l'unité. */
function uniteEtIndication(unite: string | null | undefined, placeholder: string | undefined) {
  const indication = placeholder?.trim();
  if (unite === undefined && indication?.startsWith("€/")) return { unite: indication, placeholder: "" };
  const retenue = unite === undefined ? "€" : unite;
  if (!retenue || indication === undefined) return { unite: retenue, placeholder };
  return { unite: retenue, placeholder: indication.replace(/\s*€$/, "") };
}

/** L'unité qu'un libellé annonce entre parenthèses (« Charges (€/an) » donne
 *  « €/an ») ; aucune, la case garde son « € ». La case dit alors la même
 *  période que son libellé, y compris une fois remplie. */
export function uniteDuLibelle(libelle: string): string | undefined {
  return /\((€\/[a-zé]+)\)\s*$/.exec(libelle)?.[1];
}

export default function ChampMontant({
  unite: uniteDemandee,
  ...props
}: React.ComponentProps<typeof ChampMontantNu> & {
  /** L'unité écrite dans la case : « € » par défaut, « €/mois », ou `null`
   *  quand l'appelant la porte lui-même. */
  unite?: string | null;
}) {
  const { unite, placeholder } = uniteEtIndication(uniteDemandee, props.placeholder);
  if (!unite) return <ChampMontantNu {...props} placeholder={placeholder} />;
  const classes = (props.className ?? "").split(/\s+/).filter(Boolean);
  const placement = classes.filter((c) => PLACEMENT.test(c));
  const reste = classes.filter((c) => !PLACEMENT.test(c));
  return (
    <ChampMontantNu
      {...props}
      placeholder={placeholder}
      className={cn(...reste, "w-full", unite.length > 1 ? "pr-14" : "pr-7")}
      cadre={(champ) => (
        <div className={cn("relative", placement.length > 0 ? placement : "w-full")}>
          {champ}
          <span
            aria-hidden
            className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-xs text-muted-foreground"
          >
            {unite}
          </span>
        </div>
      )}
    />
  );
}

function ChampMontantNu({
  value,
  onChange,
  onKeyDown,
  cadre = (champ) => champ,
  ...props
}: Omit<React.ComponentProps<typeof Input>, "value" | "onChange" | "type"> & {
  value: string;
  /** La valeur STOCKÉE (chiffres nus), jamais ce qui est à l'écran. */
  onChange: (valeur: string) => void;
  /** Ce qui entoure la case (son unité), sans toucher au signal en dessous. */
  cadre?: (champ: React.ReactNode) => React.ReactNode;
}) {
  const champ = useRef<HTMLInputElement>(null);
  // Posé par la frappe, consommé par le replacement : hors frappe il vaut
  // `null` et le curseur ne bouge pas (un chargement de fiche, une valeur
  // écrite par l'analyse d'un rendez-vous).
  const aReplacer = useRef<number | null>(null);
  // Le sens de la suppression en cours : Suppr et retour arrière produisent la
  // MÊME frappe quand ils mangent un séparateur, et visent deux chiffres
  // opposés. La touche est la seule à le savoir.
  const sensSuppression = useRef<"avant" | "apres">("avant");
  const affiche = montantGroupe(value);
  // Ni deviné ni rendu faux : une frappe de chiffres que la case ne sait pas
  // lire (« 1,234 » : décimale française ou millier anglais ?) se dit.
  const ambigu = montantAmbigu(value);
  const idSignal = useId();

  useLayoutEffect(() => {
    const input = champ.current;
    if (!input || aReplacer.current === null) return;
    const position = positionApres(affiche, aReplacer.current);
    aReplacer.current = null;
    input.setSelectionRange(position, position);
  });

  return (
    <>
    {cadre(<Input
      {...props}
      /* CALÉ À DROITE : un montant se lit par ses
         unités, et les colonnes de chiffres du produit sont toutes à droite ;
         à gauche, deux cases l'une sous l'autre ne se comparaient pas. Un
         appelant garde la main (`text-left` l'emporte, fusion `cn`). */
      className={cn("text-right tabular-nums", props.className)}
      ref={champ}
      type="text"
      inputMode="decimal"
      value={affiche}
      aria-invalid={ambigu || props["aria-invalid"]}
      aria-describedby={ambigu ? idSignal : props["aria-describedby"]}
      onKeyDown={(e) => {
        if (e.key === "Delete") sensSuppression.current = "apres";
        else if (e.key === "Backspace") sensSuppression.current = "avant";
        onKeyDown?.(e);
      }}
      onChange={(e) => {
        const saisi = e.target.value;
        const frappe = frappeMontant(
          saisi,
          e.target.selectionStart ?? saisi.length,
          value,
          sensSuppression.current,
        );
        aReplacer.current = frappe.avant;
        onChange(frappe.valeur);
      }}
    />)}
    {ambigu && (
      <p id={idSignal} className="typo-erreur-champ">
        Montant ambigu : écrivez 1 234,56.
      </p>
    )}
    </>
  );
}

/**
 * La même case pour les écrans dont le montant est un NOMBRE (affaires,
 * business potentiel, signature d'une proposition) : leur état et leur API
 * comptent en nombres, quand le bilan patrimonial stocke des chaînes.
 *
 * Un brouillon vit le temps de la frappe : « 1250, » n'est pas encore un
 * nombre, et l'aller-retour par `Number` l'effacerait sous les doigts (même
 * parti pris que `commun/ChampPoids`). Le parent, lui, reçoit le nombre à
 * chaque frappe, comme avant.
 */
export function ChampMontantNombre({
  value,
  onChange,
  onBlur,
  ...props
}: Omit<React.ComponentProps<typeof ChampMontant>, "value" | "onChange"> & {
  /** Absent tant que rien n'est saisi (ligne neuve) : la case reste vide. */
  value: number | null | undefined;
  onChange: (montant: number) => void;
}) {
  const [brouillon, setBrouillon] = useState<string | null>(null);
  return (
    <ChampMontant
      {...props}
      // Hors frappe, les centimes s'écrivent à la française : « 150 000,5 »
      // et non « 150 000.5 ».
      // Au centime : un montant calculé par le parent (« 1234,567 ») se lirait
      // sinon comme une frappe ambiguë.
      value={brouillon ?? (value ? String(Math.round(value * 100) / 100).replace(".", ",") : "")}
      onChange={(texte) => {
        setBrouillon(texte);
        // Une frappe ambiguë (« 1,234 ») ne donne pas de montant au parent :
        // la case la signale, l'écran n'enregistre pas 1,23 € à sa place.
        onChange(montantAmbigu(texte) ? 0 : montantEnNombre(texte));
      }}
      onBlur={(e) => {
        // Le brouillon rendu, c'est la valeur du parent qui commande de
        // nouveau : un montant corrigé ailleurs (calcul, rechargement) se voit.
        // Sauf une frappe ambiguë : rendue, elle s'effacerait avec son motif,
        // et le refus deviendrait muet.
        if (!(brouillon !== null && montantAmbigu(brouillon))) setBrouillon(null);
        onBlur?.(e);
      }}
    />
  );
}
