/**
 * Le plafond d'épargne retraite lu sur l'avis d'imposition, en tête de la
 * section Fiscalité du bilan.
 *
 * Pourquoi cette carte existe : le plafond est la donnée la plus
 * directement actionnable de l'avis - il chiffre, à l'euro près, ce que
 * le client peut verser sur un PER en le déduisant de son revenu
 * imposable.
 *
 * Pourquoi la section Fiscalité et pas Objectifs : le plafond se lit en
 * regard de la TMI, du revenu fiscal de référence et du nombre de parts,
 * qui viennent du MÊME avis. Le CGP a la photo fiscale complète sous les
 * yeux au moment où il chiffre le versement.
 *
 * Choix d'UI :
 * - la carte se rend TOUJOURS (contrairement au bandeau de propositions,
 *   qui disparaît quand il est vide) : un état vide sobre dit au CGP que
 *   l'information existe et d'où elle viendrait, plutôt que de laisser
 *   croire que le logiciel ne sait pas la lire ;
 * - un seul avis affiché, le plus récent : deux millésimes côte à côte
 *   feraient hésiter sur le plafond à utiliser ;
 * - la source est nommée (année des revenus, date d'établissement) : un
 *   montant fiscal sans son millésime n'est pas exploitable ;
 * - en couple, les DEUX plafonds, SÉPARÉS : c'est une enveloppe
 *   personnelle, on épuise d'abord ses propres plafonds avant ceux du
 *   conjoint (mutualisation). Seule la ligne de
 *   total du foyer additionne les deux, pour le disponible et le montant à
 *   risque ; l'enveloppe de chacun reste la sienne. Cette ligne pour un
 *   couple soumis à imposition commune
 *   seulement (`mutualisation`, CGI art. 163 quatervicies) ; deux foyers
 *   fiscaux ne mutualisent rien. Jumelle : `rapports/bilan._plafonds_retraite`.
 */
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Info, PiggyBank } from "lucide-react";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { dateMoyenne, euros } from "@/lib/formats";
import ChampMontant from "@/components/commun/ChampMontant";
import { ValeurProposee } from "@/components/commun/ValeurProposee";
import { montantEnNombre } from "@/lib/formats";
import { anneeQuiExpire, anneesAffichees, cumulPlafonds, plafondDeLAnnee, type PlafondsParAnnee } from "@/lib/plafonds-retraite";
import { usePropositionsExtraction } from "@/hooks/useCrm";
import type { PropositionExtraction } from "@/lib/api-types";

const CHAMP_PLAFOND = "plafond_epargne_retraite";
const CHAMP_PLAFOND_2 = "plafond_epargne_retraite_declarant_2";
/** Le détail du tableau de l'avis par année de la
 *  carte, `{"2026": "6180", "2025": "2490", ...}` (`avis_imposition`). */
const CHAMP_DETAIL = "plafond_epargne_retraite_par_annee";
const CHAMP_DETAIL_2 = "plafond_epargne_retraite_par_annee_declarant_2";

/** Le montant de chaque année, ou null. */
export type DetailParAnnee = Record<string, string>;

export type PlafondLu = {
  declarant1: string;
  declarant2: string | null;
  anneeRevenus: string | null;
  dateEtablissement: string | null;
  /** Le plafond détaillé par année, quand l'avis imprime son tableau. */
  detail1?: DetailParAnnee | null;
  detail2?: DetailParAnnee | null;
};

/** Le détail lu (JSON), ou null s'il ne se relit pas en montants par année. */
function detailLu(valeur: string | null): DetailParAnnee | null {
  if (valeur === null) return null;
  try {
    const lu: unknown = JSON.parse(valeur);
    if (!lu || typeof lu !== "object" || Array.isArray(lu)) return null;
    const entrees = Object.entries(lu as Record<string, unknown>);
    if (entrees.length === 0 || entrees.some(([a, m]) => !/^\d{4}$/.test(a) || plafondEnNombre(String(m)) === null)) return null;
    return Object.fromEntries(entrees.map(([a, m]) => [a, String(m)]));
  } catch {
    return null;
  }
}

/**
 * Le plafond du dernier avis analysé, ou null si aucun ne l'a donné.
 *
 * Les propositions arrivent les plus récentes d'abord et le
 * plafond, l'année et la date d'établissement sont trois lignes d'une même
 * pièce : on retient la PREMIÈRE pièce qui porte un plafond, puis on ne
 * lit l'année et la date QUE sur celle-là. Sans ce regroupement par
 * `piece_id`, un avis récent pourrait être daté par un ancien.
 *
 * Une proposition REFUSÉE est exclue : le CGP a dit que cette lecture
 * était fausse, la carte ne la ressort pas.
 */
export function plafondDuDernierAvis(
  elements: PropositionExtraction[],
): PlafondLu | null {
  const retenues = elements.filter((e) => e.statut !== "refusee");
  const porteuse = retenues.find((e) => e.champ === CHAMP_PLAFOND);
  if (!porteuse) return null;
  const memePiece = retenues.filter((e) => e.piece_id === porteuse.piece_id);
  const valeur = (champ: string) =>
    memePiece.find((e) => e.champ === champ)?.valeur ?? null;
  return {
    declarant1: porteuse.valeur,
    declarant2: valeur(CHAMP_PLAFOND_2),
    anneeRevenus: valeur("annee_revenus"),
    dateEtablissement: valeur("date_etablissement"),
    detail1: detailLu(valeur(CHAMP_DETAIL)),
    detail2: detailLu(valeur(CHAMP_DETAIL_2)),
  };
}

/** La valeur d'un plafond lu sur l'avis, en nombre ; null si elle ne se relit pas. */
function plafondEnNombre(valeur: string): number | null {
  const nombre = Number(valeur.replace(/\s/g, "").replace(",", "."));
  return Number.isNaN(nombre) ? null : nombre;
}

/** « 6 240 € » : un plafond se lit à l'euro près, jamais en « 6K€ ».
 *  La valeur arrive en texte de l'avis d'imposition : ce qui ne se relit pas
 *  comme un nombre repart tel quel, on n'abîme pas ce qu'on n'a pas compris. */
function plafondLisible(valeur: string): string {
  const nombre = plafondEnNombre(valeur);
  return nombre === null ? valeur : euros(nombre);
}


/**
 * Le plafond de l'avis proposé dans les cases de
 * la carte, en grisé, à valider. En couple, les montants de chaque déclarant,
 * jamais cumulés dans une case (enveloppe personnelle).
 *
 * Le « plafond pour les cotisations versées en N »
 * de l'avis est un CUMUL, reliquats des trois années précédentes compris ; posé
 * dans la case de l'année N, il se recompterait avec les reliquats saisis
 * (20 080 € de cumul pour 13 130 € de plafond), et le montant à risque
 * resterait vide. Seul le détail par année lu dans le tableau de l'avis se propose,
 * chaque montant dans la case de son année (`avis_imposition`) ; sans détail,
 * rien n'est proposé, le total reste affiché en tête de la carte. Rien de nul,
 * rien d'illisible.
 */
export function proposerPlafondsDeLAvis(
  plafond: PlafondLu,
): { declarant1: DetailParAnnee; declarant2: DetailParAnnee | null } | null {
  const montants = (detail: DetailParAnnee | null | undefined): DetailParAnnee | null => {
    if (!detail) return null;
    const retenus = Object.entries(detail).flatMap(([annee, valeur]) => {
      const nombre = plafondEnNombre(valeur);
      return nombre !== null && Math.round(nombre) > 0 ? [[annee, String(Math.round(nombre))] as const] : [];
    });
    return retenus.length > 0 ? Object.fromEntries(retenus) : null;
  };
  const declarant1 = montants(plafond.detail1);
  return declarant1 === null ? null : { declarant1, declarant2: montants(plafond.detail2) };
}

function source(plafond: PlafondLu): string {
  const millesime = plafond.anneeRevenus
    ? `Avis ${plafond.anneeRevenus}`
    : "Avis d'imposition";
  return plafond.dateEtablissement
    ? `${millesime}, établi le ${dateMoyenne(plafond.dateEtablissement)}`
    : millesime;
}

type RangeeDeclarant = {
  titre: string;
  plafonds?: PlafondsParAnnee;
  surPlafonds: (plafonds: PlafondsParAnnee) => void;
  /** Le montant proposé de chaque année. */
  proposition: DetailParAnnee | null;
};

/** Le format COMPACT, l'année N et les trois
 *  précédentes en colonnes. Chaque déclarant nommé par son
 *  prénom, son cumul à lui (enveloppe personnelle). Un seul
 *  tableau, une ligne par déclarant, puis une ligne de total du foyer : le
 *  disponible des déclarants et le montant à risque au 31/12, en rouge.
 *  La plus ancienne année, perdue au 31/12 si elle n'est pas utilisée, se
 *  signale en rouge dans chaque ligne. Une personne seule : ni prénom ni total
 *  du foyer, qui redirait son cumul ; le montant à risque sous sa ligne. */
function TableauPlafonds({ rangees, aujourdhui, mutualisation }: { rangees: RangeeDeclarant[]; aujourdhui?: Date; mutualisation: boolean }) {
  const annees = anneesAffichees(aujourdhui);
  const expirantes = rangees.filter((r) => anneeQuiExpire(r.plafonds, montantEnNombre, aujourdhui) !== null);
  /* Le total de ce qui sera perdu au
     31/12, l'année la plus ancienne de chaque déclarant additionnée. */
  const plusAncienne = annees[annees.length - 1];
  const totalARisque = expirantes.reduce((t, r) => t + plafondDeLAnnee(r.plafonds, plusAncienne, montantEnNombre), 0);
  const disponible = rangees.reduce((t, r) => t + cumulPlafonds(r.plafonds, montantEnNombre, aujourdhui), 0);
  const plusieurs = rangees.length > 1;
  const totalFoyer = plusieurs && mutualisation;
  const aRisque = expirantes.length > 0 && (
    <span className="font-bold text-destructive" data-testid="total-plafonds-a-risque">
      À risque au 31/12 : {euros(totalARisque)}
    </span>
  );
  return (
    <div className="mt-3 overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-xs text-muted-foreground">
            {plusieurs && <th className="pr-2 text-left font-normal">Déclarant</th>}
            {annees.map((annee) => <th key={annee} className="px-1 text-right font-normal">{annee}</th>)}
            <th className="pl-2 text-right font-normal">Cumul</th>
          </tr>
        </thead>
        <tbody>
          {rangees.map((r) => {
            const expire = anneeQuiExpire(r.plafonds, montantEnNombre, aujourdhui);
            return (
              <tr
                key={r.titre} data-testid="plafonds-par-annee" className="align-top"
                aria-label={plusieurs ? `Plafonds de ${r.titre}` : undefined}
              >
                {plusieurs && (
                  <th scope="row" className="whitespace-nowrap py-1 pr-2 text-left font-medium leading-8">{r.titre}</th>
                )}
                {annees.map((annee) => (
                  <td key={annee} className="px-1 py-1">
                    <ChampMontant
                      aria-label={`Plafond ${annee}${plusieurs ? ` ${r.titre}` : ""}`}
                      className={`h-8 min-w-[5.5rem] ${annee === expire ? "font-bold text-destructive" : ""}`}
                      value={r.plafonds?.[annee] ?? ""}
                      onChange={(montant) => r.surPlafonds({ ...r.plafonds, [annee]: montant })}
                    />
                    {r.proposition?.[annee] && !(r.plafonds?.[annee] ?? "").trim() && (
                      <ValeurProposee
                        libelle="plafond de l'avis"
                        valeur={euros(Number(r.proposition[annee]))}
                        onValider={() => r.surPlafonds({ ...r.plafonds, [annee]: r.proposition![annee] })}
                      />
                    )}
                  </td>
                ))}
                <td className="py-1 pl-2 text-right font-semibold tabular-nums leading-8" data-testid="cumul-plafonds">
                  {euros(cumulPlafonds(r.plafonds, montantEnNombre, aujourdhui))}
                </td>
              </tr>
            );
          })}
        </tbody>
        {(totalFoyer || aRisque) && (
          <tfoot>
            {totalFoyer ? (
              <tr className="border-t" data-testid="total-foyer-plafonds">
                <th scope="row" className="whitespace-nowrap pr-2 pt-2 text-left font-medium">Total foyer</th>
                <td colSpan={annees.length} className="px-1 pt-2">{aRisque}</td>
                <td className="pl-2 pt-2 text-right font-semibold tabular-nums" data-testid="cumul-foyer">{euros(disponible)}</td>
              </tr>
            ) : (
              <tr>
                <td colSpan={annees.length + (plusieurs ? 2 : 1)} className="px-1 pt-2">{aRisque}</td>
              </tr>
            )}
          </tfoot>
        )}
      </table>
    </div>
  );
}

export function PlafondEpargneRetraiteCard({
  personneId, plafonds, surPlafonds, plafonds2, surPlafonds2, aujourdhui,
  nom1 = "Déclarant 1", nom2 = "Déclarant 2", secondEnPremier = false, mutualisation = false,
}: {
  /** Couple soumis à imposition commune, la ligne « Total foyer ». */
  mutualisation?: boolean;
  /** Le déclarant 2 est le client référent, son bloc vient en premier. */
  secondEnPremier?: boolean;
  personneId: string;
  aujourdhui?: Date;
  /** Le prénom de chaque déclarant, qui nomme son bloc. */
  nom1?: string;
  nom2?: string;
  /** Le détail par année du déclarant 1, saisi à la main ou validé depuis l'avis. */
  plafonds?: PlafondsParAnnee;
  surPlafonds?: (plafonds: PlafondsParAnnee) => void;
  /** Couple : le détail du déclarant 2, séparé (enveloppe personnelle). */
  plafonds2?: PlafondsParAnnee;
  surPlafonds2?: (plafonds: PlafondsParAnnee) => void;
}) {
  /* Le plafond lu sur le dernier avis d'imposition déposé ; sans lecture
     (pas d'avis, ou IA désactivée), le plafond se saisit à la main. */
  const propositionsQ = usePropositionsExtraction(personneId);
  const plafond = plafondDuDernierAvis(propositionsQ.data?.elements ?? []);
  const proposees = plafond ? proposerPlafondsDeLAvis(plafond) : null;
  const proposition1 = proposees?.declarant1 ?? null;
  const proposition2 = proposees?.declarant2 ?? null;

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <PiggyBank className="h-4 w-4 text-accent" />
          Plafond d'épargne retraite disponible
          {/* Le millésime de l'avis, seule trace de la source : le plafond
              en dépend. En infobulle. */}
          {plafond && (
            <TooltipProvider>
              <Tooltip>
                <TooltipTrigger asChild>
                  <span tabIndex={0} aria-label={source(plafond)} className="cursor-help text-muted-foreground">
                    <Info className="h-3.5 w-3.5" />
                  </span>
                </TooltipTrigger>
                <TooltipContent>
                  <p className="text-xs">{source(plafond)}</p>
                </TooltipContent>
              </Tooltip>
            </TooltipProvider>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {plafond === null ? (
          <p className="text-sm text-muted-foreground">
            Aucun avis d'imposition analysé : saisissez le plafond de chaque année, tel qu'il
            figure sur l'avis.
          </p>
        ) : (
          <p className="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
            <span className="text-xs text-muted-foreground">Plafond de l'avis</span>
            <span>
              {plafond.declarant2 && <span className="mr-1 text-xs text-muted-foreground">Déclarant 1</span>}
              <span className="font-semibold tabular-nums">{plafondLisible(plafond.declarant1)}</span>
            </span>
            {plafond.declarant2 && (
              <span>
                <span className="mr-1 text-xs text-muted-foreground">Déclarant 2</span>
                <span className="font-semibold tabular-nums">{plafondLisible(plafond.declarant2)}</span>
              </span>
            )}
          </p>
        )}
        {surPlafonds && (
          <TableauPlafonds
            aujourdhui={aujourdhui} mutualisation={mutualisation}
            rangees={((rangees) => (secondEnPremier && rangees.length === 2 ? [rangees[1], rangees[0]] : rangees))([
              { titre: surPlafonds2 ? nom1 : "Plafond", plafonds, surPlafonds, proposition: proposition1 },
              /* Deux prénoms identiques (ou deux replis) : la clé et le nom restent distincts. */
              ...(surPlafonds2 ? [{ titre: nom2 === nom1 ? `${nom2} (2)` : nom2, plafonds: plafonds2, surPlafonds: surPlafonds2, proposition: proposition2 }] : []),
            ])}
          />
        )}
      </CardContent>
    </Card>
  );
}
