/**
 * « Moyens d'investissement » (et non « Moyens
 * retenus pour le R1 »), un tableau Monsieur · Madame · « Total foyer ».
 * a) la capacité d'épargne mensuelle, les versements déjà en place dessous ;
 * b) l'enveloppe confiée, avec sous le total « soit X % du
 * patrimoine financier · indicatif ». Pas de colonne « Commun » : « Total
 * foyer », qui n'est pas un bien détenu à deux.
 *
 * Le total se calcule (Monsieur + Madame) et reste modifiable : sa case vide
 * montre l'addition en indication ; une saisie prime tant qu'on ne l'efface
 * pas ; les deux personnes vides, le CGP saisit le total directement. Une
 * personne seule n'a qu'une case par ligne, son total. Le calcul et le
 * stockage : `lib/moyens-investissement`.
 */
import type { ReactNode } from "react";

import ChampMontant from "@/components/commun/ChampMontant";
import { euros, montantEnNombre, montantGroupe, pourcentage } from "@/lib/formats";
import {
  capaciteDuFoyer, caseLue, CLES_CAPACITE, CLES_ENVELOPPE, enveloppeDuFoyer, type MoyenDuFoyer,
} from "@/lib/moyens-investissement";
import { partDuPatrimoineFinancier } from "@/lib/objectifs-r1";

/** La grille des montants à trois cases de la fiche (`GrilleMontants`) : le
 *  libellé prend la place, puis Monsieur · Madame · Total foyer.
 *  Au téléphone, trois cases de ~90 px coupaient
 *  les montants derrière leur unité (« 20( €/mois ») ; sous `sm`, une ligne par
 *  personne (et par total) : le prénom à gauche, la case sur le reste. */
const COLONNES = "grid grid-cols-1 items-start gap-x-3 gap-y-1.5 sm:grid-cols-[minmax(0,1fr)_repeat(3,9rem)]";
/** Une case de personne ou de total : sous `sm`, [prénom | case et notes]. */
const CELLULE = "grid min-w-0 grid-cols-[6rem_minmax(0,1fr)] items-start gap-x-3 sm:block";
const NOM_SOUS_SM = "truncate pt-2.5 text-xs text-muted-foreground sm:hidden";
const NOTE = "text-xs text-muted-foreground";

/** « dont X €/mois déjà en place », le détail des supports en infobulle. */
export type DejaEnPlace = { texte: string; detail: string };

type Position = "personne1" | "personne2";

/** Un montant calculé, à l'écrit d'une case : au centime, virgule française
 *  (une somme de flottants ferait « 300.29999999999995 »). */
const enSaisie = (montant: number) => String(Math.round(montant * 100) / 100).replace(".", ",");
type Cles = { personne1: string; personne2: string; foyer: string };

export function MoyensInvestissement({ fiche, poser, personnes, patrimoineFinancier, versementsEnPlace, dejaEnPlace = {} }: {
  fiche: Record<string, unknown>;
  poser: (cle: string, valeur: string) => void;
  /** Les personnes du foyer, dans l'ordre de l'écran ; une seule : pas de colonnes. */
  personnes: readonly { position: Position; libelle: string }[];
  patrimoineFinancier: number;
  /** Les versements déjà en place que nulle case ne porte (une case
   *  commune d'avant, les enfants, le non attribué), en lignes sous la capacité. */
  versementsEnPlace?: ReactNode;
  /** « dont X €/mois déjà en place » sous
   *  la case de capacité de chaque personne (la case unique d'une personne
   *  seule : `personne1`). */
  dejaEnPlace?: Partial<Record<Position, DejaEnPlace>>;
}) {
  const capacite = capaciteDuFoyer(fiche, montantEnNombre);
  const enveloppe = enveloppeDuFoyer(fiche, montantEnNombre);
  const colonnes = personnes.length > 1;
  const part = enveloppe.total !== null ? partDuPatrimoineFinancier(enveloppe.total, patrimoineFinancier) : null;
  const brut = (cle: string) => String(fiche[cle] ?? "");
  /* Un montant négatif d'avant se lit comme une case vide, à l'écran aussi. */
  const valeur = (cle: string) => (brut(cle).trim() !== "" && caseLue(brut(cle), montantEnNombre) === null ? "" : brut(cle));

  const sousLaCase = (position: Position) => {
    const deja = dejaEnPlace[position];
    return deja ? (
      <p className={`${NOTE} text-right`} title={deja.detail} data-testid="deja-en-place">{deja.texte}</p>
    ) : null;
  };
  const ligne = ({ label, precision, unite, cles, moyen, autres, sousLeTotal, sansSigne, sousLaCasePersonne }: {
    label: string; precision?: string; unite: string; cles: Cles; moyen: MoyenDuFoyer;
    /** Les clés que la case unique d'une personne seule remplace (la case commune d'avant). */
    autres: string[];
    sousLeTotal?: ReactNode;
    sansSigne?: boolean;
    /** Sous la case de chaque personne. */
    sousLaCasePersonne?: (position: Position) => ReactNode;
  }) => {
    const nettoye = (montant: string) => (sansSigne ? montant.replace("-", "") : montant);
    const totalCalcule = moyen.manuel === null && moyen.addition !== null;
    return (
      <div role="group" aria-label={label} className={COLONNES}>
        <div className="min-w-0 sm:pt-2">
          <span className="text-sm">{label}</span>
          {precision && <p className={NOTE}>{precision}</p>}
        </div>
        {colonnes ? (
          <>
            {personnes.map((p) => (
              <div key={p.position} className={CELLULE}>
                <span aria-hidden className={NOM_SOUS_SM}>{p.libelle}</span>
                <div className="min-w-0 space-y-0.5">
                  <ChampMontant
                    aria-label={`${label} - ${p.libelle}`} value={valeur(cles[p.position])}
                    onChange={(montant) => poser(cles[p.position], nettoye(montant))}
                    unite={unite} className="h-9 w-full min-w-0"
                  />
                  {sousLaCasePersonne?.(p.position)}
                </div>
              </div>
            ))}
            <div className={CELLULE} data-testid="total-foyer">
              <span aria-hidden className={NOM_SOUS_SM}>Total foyer</span>
              <div className="min-w-0 space-y-0.5">
                <ChampMontant
                  aria-label={`${label} - Total foyer`} value={valeur(cles.foyer)}
                  /* L'addition en indication : la case vide n'est pas remplie. */
                  placeholder={totalCalcule ? montantGroupe(enSaisie(moyen.addition as number)) : undefined}
                  onChange={(montant) => poser(cles.foyer, nettoye(montant))}
                  unite={unite} className="h-9 w-full min-w-0 font-medium"
                />
                {totalCalcule && (
                  <p className={NOTE} data-testid="total-calcule">{personnes.map((p) => p.libelle).join(" + ")}</p>
                )}
                {moyen.manuel !== null && moyen.addition !== null && moyen.manuel !== moyen.addition && (
                  <p className={NOTE} data-testid="total-saisi">Saisi à la main ; vider pour recalculer</p>
                )}
                {sousLeTotal}
              </div>
            </div>
          </>
        ) : (
          <div className="min-w-0 space-y-0.5 sm:col-start-4">
            <ChampMontant
              aria-label={label}
              value={moyen.manuel !== null ? valeur(cles.foyer) : moyen.addition !== null ? enSaisie(moyen.addition) : ""}
              onChange={(montant) => {
                /* La case unique range tout dans le total : une ancienne saisie par
                   personne ou commune ne s'y additionne plus en douce. */
                for (const cle of [cles.personne1, cles.personne2, ...autres]) if (brut(cle) !== "") poser(cle, "");
                poser(cles.foyer, nettoye(montant));
              }}
              unite={unite} className="h-9 w-full min-w-0"
            />
            {sousLaCasePersonne?.("personne1")}
            {sousLeTotal}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-3">
      {colonnes && (
        <div aria-hidden className={`hidden sm:grid ${COLONNES}`}>
          <span />
          {[...personnes.map((p) => p.libelle), "Total foyer"].map((nom) => (
            <span key={nom} className="min-w-0 pr-3 text-right text-xs font-medium text-muted-foreground">
              <span className="block truncate">{nom}</span>
            </span>
          ))}
        </div>
      )}
      {ligne({
        label: "Capacité d'épargne mensuelle", unite: "€/mois", cles: CLES_CAPACITE, moyen: capacite,
        /* Pas de capacité négative, comme l'enveloppe. */
        autres: [CLES_CAPACITE.ancienne], sansSigne: true, sousLaCasePersonne: sousLaCase,
        /* L'ancienne case commune n'a plus de colonne : elle compte, se dit,
           et s'efface (elle était « lue et corrigeable »). */
        sousLeTotal: colonnes && capacite.manuel === null && capacite.ancienne ? (
          <p className={NOTE} data-testid="capacite-commune-d-avant">
            dont {euros(capacite.ancienne)}/mois en commun (ancienne saisie)
            <>
              {" · "}
              <button
                type="button" className="underline underline-offset-2 hover:text-foreground"
                onClick={() => poser(CLES_CAPACITE.ancienne, "")}
              >
                effacer
              </button>
            </>
          </p>
        ) : null,
      })}
      {versementsEnPlace}
      {ligne({
        label: "Enveloppe confiée", precision: "Montant que le client souhaite intégrer à la préconisation",
        unite: "€", cles: CLES_ENVELOPPE, moyen: enveloppe, autres: [], sansSigne: true,
        sousLeTotal: part !== null ? (
          <p className={`${NOTE} text-right`} data-testid="part-confiee">
            soit {part === 0 ? "moins de 1 %" : pourcentage(part, 0)} du patrimoine financier · indicatif
          </p>
        ) : null,
      })}
    </div>
  );
}
