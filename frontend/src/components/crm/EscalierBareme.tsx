/**
 * Le barème de l'impôt en escalier, à la place de barres des tranches (peu
 * lisibles : la tranche à 11 % paraissait plus avancée que celle à 30 %).
 * Chaque marche est une tranche : hauteur =
 * taux, montant de la fraction du revenu au-dessus ; la marche de la TMI est
 * mise en avant, une tranche non atteinte est en pointillé. Toutes les
 * marches ont la même largeur (la largeur au revenu imposé donnerait les
 * trois quarts aux tranches à 0 et 11 %). Sous l'escalier, l'impôt estimé,
 * décote comprise : elle ne change ni les marches ni la TMI.
 * Entre deux marches, en or, le seuil de passage
 * à la tranche suivante, seuils du barème × parts du quotient (celles de base
 * quand le plafonnement joue). L'impôt estimé se libelle « au barème,
 * avant réductions et crédits d'impôt · indicatif », qui explique l'écart avec
 * l'impôt de l'avis. Pas de mention « Seuils de passage à la tranche
 * suivante : barème × N parts » sous l'escalier. Le seuil entre 0 et 11 % se
 * lit en or comme les autres ; la tranche à 0 % remplie ne redit pas au-dessus de
 * sa marche ce montant (partie de zéro, sa fraction EST ce seuil).
 *
 * Calcul de sensibilisation : mention « Estimation indicative », jamais
 * dans le bilan imprimé ni les documents de conformité. Le calcul vit dans
 * `lib/escalier-fiscal.ts` et `lib/estimation-impot.ts`.
 */
import { AlertTriangle, Info } from "lucide-react";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { euros } from "@/lib/formats";
import type { TrancheBaremeIR } from "@/lib/bilan-revenus";
import { alerteTmi, escalierFiscal, type MarcheEscalier } from "@/lib/escalier-fiscal";
import { partsDuQuotient } from "@/lib/bilan-fiscalite";
import { impotEstime, type Decote } from "@/lib/estimation-impot";

/** Hauteur de la marche la plus haute, et celle d'une tranche à 0 % (visible). */
const HAUTEUR_MAX_PX = 96;
const HAUTEUR_MIN_PX = 6;
/** La largeur plancher d'une marche, partagée par la rangée des seuils
 *  pour qu'ils tombent entre deux marches. 5rem : un montant à sept
 *  chiffres tient au-dessus de sa marche. */
const MARCHE = "flex min-w-[5rem] flex-col justify-end";
const MEME_LARGEUR = { flexGrow: 1, flexShrink: 1, flexBasis: 0 };

/** La tranche à 0 % part de zéro ; remplie, sa fraction
 *  vaut le seuil doré écrit à sa droite, qui seul la dit (pas deux fois). */
function fractionEgaleAuSeuil(m: MarcheEscalier): boolean {
  return m.seuilBas === 0 && m.seuilHaut !== null && Math.round(m.montant) === Math.round(m.seuilHaut);
}

/** « 2 parts », « 2,5 parts » : la virgule française. */
const enParts = (n: number) => `${String(n).replace(".", ",")} ${n > 1 ? "parts" : "part"}`;

/** Pas de phrase « barème × N parts » sous l'escalier ; quand le quotient
 *  familial est plafonné, les seuils dorés
 *  suivent les parts de base et non les parts du foyer. Une infobulle discrète
 *  dans l'en-tête le dit (rien sous le graphique). Le texte, pour les tests. */
export function noteSeuilsPlafonnes(partsDesSeuils: number, parts: number): string | null {
  const foyer = parts > 0 ? parts : 1;
  if (partsDesSeuils === foyer) return null;
  return `Quotient familial plafonné : les seuils de passage suivent ${enParts(partsDesSeuils)} (parts de base), pas les ${enParts(foyer)} du foyer.`;
}

/** Le libellé explique l'écart avec l'impôt de l'avis. */
const LIBELLE_IMPOT_ESTIME = "Impôt estimé au barème, avant réductions et crédits d'impôt · indicatif";

export function EscalierBareme({ revenuImposable, parts, tranches, tmiSaisie, annee, plafonnement = null, revenuSaisi = true, decote = null }: {
  /** Le revenu imposable saisi depuis l'avis, sinon estimé ; `null` : état vide. */
  revenuImposable: number | null;
  /** Le nombre de parts retenu par la fiche. */
  parts: number;
  tranches: TrancheBaremeIR[];
  /** La TMI saisie (« 30% ») : une estimation différente se signale. */
  tmiSaisie: string | null | undefined;
  /** L'année du barème (`revenus.bareme_ir_annee`). */
  annee: number | null | undefined;
  /** Le plafonnement du quotient familial (`plafonnementDuQuotient`) : quand il
   *  joue, seuils et TMI suivent les parts de base. */
  plafonnement?: { partsDeBase: number; plafond: number } | null;
  /** Faux quand le revenu imposable est l'estimation : la TMI de l'avis
   *  ne se confronte pas à une estimation, pas d'alerte « à vérifier ». */
  revenuSaisi?: boolean;
  /** A11 : la décote du foyer (`decoteDuFoyer`), appliquée à l'impôt estimé. */
  decote?: Decote | null;
}) {
  if (tranches.length === 0) return null;
  const titre = (note: string | null = null) => (
    <div className="flex flex-wrap items-baseline justify-between gap-2">
      <p className="text-sm font-medium">Revenu imposable par tranche du barème</p>
      <p className="flex items-center gap-1 text-xs text-muted-foreground">
        Estimation indicative{annee ? <> · barème {annee}</> : null}
        {note && (
          <TooltipProvider>
            <Tooltip>
              <TooltipTrigger asChild>
                <span tabIndex={0} aria-label={note} className="cursor-help" data-testid="seuils-plafonnes">
                  <Info aria-hidden className="h-3.5 w-3.5" />
                </span>
              </TooltipTrigger>
              {/* L'icône est au bord droit de la carte ;
                  calée sur elle (`end`), l'infobulle s'ouvre vers l'intérieur au
                  lieu de déborder de 24 px à 1 280 px, et garde 16 px du bord. */}
              <TooltipContent className="max-w-xs" align="end" collisionPadding={16}>
                <p className="text-xs">{note}</p>
              </TooltipContent>
            </Tooltip>
          </TooltipProvider>
        )}
      </p>
    </div>
  );
  if (revenuImposable == null) {
    return (
      <div className="space-y-2 border-t pt-3" data-testid="escalier-bareme">
        {titre()}
        <p className="text-sm text-muted-foreground">Saisissez le revenu imposable de l'avis.</p>
      </div>
    );
  }
  const partsDesSeuils = partsDuQuotient(revenuImposable, parts, tranches, plafonnement);
  const { marches, tmiEstimeePct } = escalierFiscal(revenuImposable, partsDesSeuils, tranches);
  const impot = impotEstime(revenuImposable, parts, tranches, plafonnement, decote);
  const tauxMax = Math.max(...marches.map((m) => m.tauxPct), 1);
  const alerte = revenuSaisi ? alerteTmi(tmiSaisie, tmiEstimeePct) : null;
  return (
    <div className="space-y-2 border-t pt-3" data-testid="escalier-bareme">
      {titre(noteSeuilsPlafonnes(partsDesSeuils, parts))}
      {/* `overflow-x-auto` : cinq marches atteintes tiennent sur un écran
          étroit en défilant plutôt qu'en débordant de la carte ; les seuils
          défilent avec elles. `role="list"` : une liste en flex perd sa
          sémantique sous VoiceOver. */}
      <div className="overflow-x-auto pb-1">
      <ul role="list" className="flex items-end gap-1 pt-1" aria-label="Revenu imposable par tranche du barème">
        {marches.map((m, rang) => (
          <li
            key={rang} data-testid={`marche-${m.tauxPct}`}
            data-tmi={String(m.tmi)} data-atteinte={String(m.atteinte)}
            aria-label={`Tranche à ${m.tauxPct} % : ${!m.atteinte ? "non atteinte" : fractionEgaleAuSeuil(m) ? "remplie" : euros(m.montant)}${m.tmi ? ", tranche marginale estimée" : ""}${m.seuilHaut !== null ? `, tranche suivante à partir de ${euros(m.seuilHaut)}` : ""}`}
            /* Même largeur pour toutes les tranches, une lecture en un
               coup d'oeil. */
            className={MARCHE} style={MEME_LARGEUR}
          >
            <span className={`mb-1 h-4 whitespace-nowrap text-center text-xs tabular-nums ${m.tmi ? "font-semibold" : "text-muted-foreground"}`}>
              {m.atteinte && !fractionEgaleAuSeuil(m) ? euros(m.montant) : ""}
            </span>
            <div
              data-marche
              className={`rounded-t-sm ${
                m.tmi ? "bg-accent" : m.atteinte ? "bg-accent/20" : "border border-b-0 border-dashed border-muted-foreground/40"
              }`}
              style={{ height: `${HAUTEUR_MIN_PX + (m.tauxPct / tauxMax) * (HAUTEUR_MAX_PX - HAUTEUR_MIN_PX)}px` }}
            />
            <span className={`mt-1 whitespace-nowrap text-center text-xs ${m.tmi ? "font-semibold" : "text-muted-foreground"}`}>
              {m.tauxPct}{" "}%
            </span>
          </li>
        ))}
      </ul>
      {/* Chaque seuil centré sur la limite droite de sa marche (même
          largeur, même écart), là où l'on passe à la suivante ; la dernière
          tranche n'en a pas. Lu par les lecteurs d'écran dans chaque marche. */}
      <div aria-hidden className="mt-1 flex gap-1">
        {marches.map((m, rang) => (
          <span key={rang} className={MARCHE} style={MEME_LARGEUR}>
            {m.seuilHaut !== null && (
              <span
                data-testid={`seuil-${m.tauxPct}`}
                className="translate-x-[calc(50%+0.125rem)] self-end whitespace-nowrap text-right text-xs font-medium tabular-nums text-[hsl(var(--marque-gold-texte))]"
              >
                {euros(m.seuilHaut)}
              </span>
            )}
          </span>
        ))}
      </div>
      </div>
      {/* Le libellé dit ce que l'estimation
          laisse de côté, d'où l'écart avec l'impôt de l'avis. Libellé à gauche,
          montant à droite, comme les lignes de synthèse. */}
      <p className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 pt-1 text-sm" data-testid="impot-estime">
        <span className="text-muted-foreground">{LIBELLE_IMPOT_ESTIME}</span>{" "}
        {/* Un impôt annuel, « €/an » comme l'impôt de l'avis. */}
        <span className="font-semibold tabular-nums">{euros(impot)}<span className="text-xs font-normal text-muted-foreground">/an</span></span>
      </p>
      {alerte && (
        <p className="flex items-center gap-1.5 text-xs text-[hsl(var(--marque-warning-texte))]" data-testid="alerte-tmi">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden />
          {alerte}
        </p>
      )}
    </div>
  );
}
