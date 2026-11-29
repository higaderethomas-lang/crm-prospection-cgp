/**
 * DÉDUCTIONS, RÉDUCTIONS ET CRÉDITS D'IMPÔT : une seule liste, un
 * « Ajouter » qui ajoute une ligne, comme les autres charges.
 * Chaque ligne : type, dispositif dans la liste propre au type (« Autre » en
 * saisie libre), montant, année de fin (elle sort un dispositif échu du
 * plafonnement des niches).
 *
 * Le STOCKAGE reste trois listes (`dispositifsDeductions`,
 * `dispositifsReductions`, `dispositifsCredits`) : les déductions de la base
 * du barème (TMI, tranches), la jauge des niches et le bilan imprimé les lisent
 * tels quels, et les lignes déjà saisies se retrouvent sans migration. Le
 * type d'une ligne est la liste qui la porte ; en changer la range dans
 * l'autre.
 *
 * Les lignes PROPOSÉES par le dispositif d'un bien locatif
 * (`lib/dispositif-bien.ts`) se lisent en grisé, montant proposé
 * compris ; « Confirmer » les enregistre dans la liste de leur type, et elles
 * comptent alors comme les autres.
 */
import { useState } from "react";

import ChampMontant from "@/components/commun/ChampMontant";
import { Button } from "@/components/ui/button";
import { EtatVide } from "@/components/commun/EtatVide";
import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { LigneDispositif } from "@/lib/bilan-fiscalite";
import type { LigneProposee } from "@/lib/dispositif-bien";
import { euros } from "@/lib/formats";

export type TypeDispositif = "deduction" | "reduction" | "credit";
export type LignesParType = Record<TypeDispositif, LigneDispositif[]>;

const TYPES: { type: TypeDispositif; libelle: string }[] = [
  { type: "deduction", libelle: "Déduction" },
  { type: "reduction", libelle: "Réduction" },
  { type: "credit", libelle: "Crédit d'impôt" },
];

export const DISPOSITIFS_PAR_TYPE: Record<TypeDispositif, string[]> = {
  deduction: ["Versements PER", "Pensions alimentaires", "Déficit foncier", "Monuments historiques"],
  reduction: ["Dons", "Pinel", "Denormandie", "Malraux", "Censi-Bouvard", "FCPI / FIP", "IR-PME", "Girardin"],
  credit: ["Emploi à domicile", "Frais de garde des jeunes enfants"],
};

const AUTRE = "Autre";

/** Range une ligne dans la liste d'un autre type. Un dispositif de l'ancienne
 *  liste n'a pas de sens dans la nouvelle : il se vide ; une saisie libre reste. */
export function changerDeType(
  lignes: LignesParType, depuis: TypeDispositif, rang: number, vers: TypeDispositif,
): LignesParType {
  if (depuis === vers) return lignes;
  const ligne = lignes[depuis][rang];
  const dispositif = DISPOSITIFS_PAR_TYPE[depuis].includes(ligne.dispositif) ? "" : ligne.dispositif;
  return {
    ...lignes,
    [depuis]: lignes[depuis].filter((_, i) => i !== rang),
    [vers]: [...lignes[vers], { ...ligne, dispositif }],
  };
}

const COLONNES = "sm:grid-cols-[8.5rem_minmax(0,1fr)_8rem_5.5rem_2rem]";

/** Une ligne affichée : sa liste et son rang stocké, que toute saisie réécrit. */
type LigneAffichee = { type: TypeDispositif; rang: number; ligne: LigneDispositif };

export function ListeDispositifs({ lignes, repris = [], proposees = [], ordonner, onChange }: {
  lignes: LignesParType;
  /** L'ordre d'AFFICHAGE des lignes (référent en premier). Chaque ligne
   *  garde son rang stocké : l'ordre enregistré ne change pas. */
  ordonner?: (affichees: LigneAffichee[]) => LigneAffichee[];
  /** Ce qui remonte de « Charges », en lecture. */
  repris?: { libelle: string; montant: number }[];
  /** Les lignes proposées par les biens, à confirmer. */
  proposees?: LigneProposee[];
  onChange: (lignes: LignesParType) => void;
}) {
  /* Les lignes passées en « Autre » pendant cette saisie : un texte libre qui
     commence comme un nom de la liste (« Dons à l'étranger ») ne referme pas
     le champ en cours de frappe. */
  const [enSaisieLibre, setEnSaisieLibre] = useState<Set<LigneDispositif>>(new Set());
  const stockees = TYPES.flatMap(({ type }) => lignes[type].map((ligne, rang) => ({ type, rang, ligne })));
  const affichees = ordonner ? ordonner(stockees) : stockees;
  const poser = (type: TypeDispositif, rang: number, patch: Partial<LigneDispositif>) =>
    onChange({ ...lignes, [type]: lignes[type].map((l, i) => (i === rang ? { ...l, ...patch } : l)) });
  return (
    <div className="space-y-2">
      {repris.map((ligne) => (
        <div key={ligne.libelle} className="flex items-center justify-between gap-3 rounded-md bg-muted/30 px-3 py-2 text-sm">
          <span>{ligne.libelle} <span className="text-xs text-muted-foreground">repris de Charges</span></span>
          <span className="tabular-nums">{euros(ligne.montant)}</span>
        </div>
      ))}
      {proposees.map((p) => (
        <div
          key={p.cle} data-testid={`proposee-${p.cle}`}
          className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-md border border-dashed px-3 py-2 text-sm text-muted-foreground"
        >
          <span className="min-w-0">
            {p.dispositif} <span className="text-xs">({TYPES.find((t) => t.type === p.type)!.libelle.toLowerCase()}, proposé depuis le bien « {p.bien} »)</span>
          </span>
          <span className="flex items-center gap-3">
            <span className="tabular-nums">{p.montant !== undefined ? `${euros(p.montant)} /an` : "Montant à saisir"}</span>
            <Button
              size="sm" variant="outline" className="h-7 text-xs"
              aria-label={`Confirmer la ligne ${p.dispositif} du bien ${p.bien}`}
              onClick={() => onChange({
                ...lignes,
                [p.type]: [...lignes[p.type], {
                  dispositif: p.dispositif, montant: p.montant !== undefined ? String(p.montant) : "",
                  anneeFin: p.anneeFin, remplace: p.cle,
                }],
              })}
            >
              Confirmer
            </Button>
          </span>
        </div>
      ))}
      {affichees.length > 0 && (
        <div aria-hidden className={`typo-micro hidden sm:grid gap-2 ${COLONNES}`}>
          <span>Type</span><span>Dispositif</span><span className="pr-3 text-right">Montant</span><span>Année de fin</span><span />
        </div>
      )}
      {affichees.map(({ type, rang, ligne }, i) => {
        const numero = i + 1;
        const liste = DISPOSITIFS_PAR_TYPE[type];
        const choix = ligne.dispositif === "" ? "" : liste.includes(ligne.dispositif) && !enSaisieLibre.has(ligne) ? ligne.dispositif : AUTRE;
        return (
          <div key={`${type}-${rang}`} className={`grid grid-cols-2 items-start gap-2 ${COLONNES}`}>
            <Select value={type} onValueChange={(v) => onChange(changerDeType(lignes, type, rang, v as TypeDispositif))}>
              <SelectTrigger className="h-9 text-sm" aria-label={`Type de la ligne ${numero}`}><SelectValue /></SelectTrigger>
              <SelectContent>{TYPES.map((t) => <SelectItem key={t.type} value={t.type}>{t.libelle}</SelectItem>)}</SelectContent>
            </Select>
            <div className="min-w-0 space-y-1">
              {/* Vide, sans texte pré-affiché. */}
              <Select value={choix} onValueChange={(v) => poser(type, rang, { dispositif: v })}>
                <SelectTrigger className="h-9 text-sm" aria-label={`Dispositif de la ligne ${numero}`}><SelectValue /></SelectTrigger>
                <SelectContent>{[...liste, AUTRE].map((d) => <SelectItem key={d} value={d}>{d}</SelectItem>)}</SelectContent>
              </Select>
              {choix === AUTRE && (
                <Input
                  value={ligne.dispositif === AUTRE ? "" : ligne.dispositif} placeholder="Précisez"
                  aria-label={`Précisez le dispositif de la ligne ${numero}`} className="h-9"
                  onChange={(e) => {
                    const suivante = { ...ligne, dispositif: e.target.value || AUTRE };
                    setEnSaisieLibre((avant) => new Set([...avant].filter((l) => l !== ligne)).add(suivante));
                    onChange({ ...lignes, [type]: lignes[type].map((l, j) => (j === rang ? suivante : l)) });
                  }}
                />
              )}
            </div>
            <ChampMontant
              value={ligne.montant} aria-label={`Montant de la ligne ${numero}`}
              className="h-9" onChange={(montant) => poser(type, rang, { montant })}
            />
            <Input
              /* « Fin » redirait l'en-tête « Année de fin » ;
                 le format attendu, lui, apprend quelque chose (et reste seul sur
                 mobile, où l'en-tête est masqué). « Montant » sans « (€) »,
                 la case porte son €. */
              value={ligne.anneeFin} inputMode="numeric" placeholder="AAAA"
              aria-label={`Année de fin de la ligne ${numero}`} className="h-9"
              onChange={(e) => poser(type, rang, { anneeFin: e.target.value.replace(/\D/g, "").slice(0, 4) })}
            />
            <CorbeilleConfirmee
              className="h-9 w-9 justify-self-end"
              libelle={`Retirer la ligne ${numero}`}
              question="Retirer cette ligne ?" action="Retirer"
              surConfirmer={() => onChange({ ...lignes, [type]: lignes[type].filter((_, j) => j !== rang) })}
            />
          </div>
        );
      })}
      {affichees.length === 0 && repris.length === 0 && proposees.length === 0 && (
        /* L'état vide commun, qui dit quoi faire. */
        <EtatVide texte="Aucun dispositif." consigne="Ajoutez ceux déjà en place." />
      )}
      <BoutonAjouter
        aria-label="Ajouter un dispositif fiscal"
        onClick={() => onChange({ ...lignes, deduction: [...lignes.deduction, { dispositif: "", montant: "", anneeFin: "" }] })}
      />
    </div>
  );
}
