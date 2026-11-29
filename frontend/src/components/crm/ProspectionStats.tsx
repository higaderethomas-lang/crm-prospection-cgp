/** Bandeau de chiffres de l'onglet Leads.
 *
 * Pas de tuile « Leads » : le badge de l'onglet porte déjà le compte des actifs,
 * et un total de cohorte prêterait à confusion à côté. Fenêtres calendaires
 * COURANTES (plageSegment) : jour = aujourd'hui, semaine = depuis lundi, mois =
 * depuis le 1er, année = depuis le 1er janvier. Le composant porte sa
 * propre requête périodisée ; la requête stats du parent reste la source
 * du badge d'onglet (jamais périodisée).
 */
import { PhoneCall, Phone, CalendarCheck } from "lucide-react";
import { PASTILLE_NEUTRE, StatCard } from "@/components/crm/StatCard";
import { useStatsProspection } from "@/hooks/useCrm";
import { plagePeriodeCrm, type PeriodeCrm } from "@/lib/analytics";
import { nombreGroupe, pourcentage } from "@/lib/formats";
import type { FiltresEquipe } from "@/lib/api-types";

/* Le segment est PILOTÉ PAR L'ÉCRAN : son sélecteur vit sur la ligne des
   onglets du CRM, pas au-dessus des tuiles. Ce composant ne rend que les
   tuiles. */
export function ProspectionStats({ filtresEquipe, actif = true, segment }: {
  filtresEquipe: FiltresEquipe;
  /** Faux tant que le périmètre de l'adresse attend ses référentiels. */
  actif?: boolean;
  /** « Tout » : sans borne, les tuiles comptent tout. */
  segment: PeriodeCrm;
}) {
  // base activité : la fenêtre porte sur la date du dernier geste d'appel,
  // pas la création du lead, pour que « combien j'ai appelé aujourd'hui »
  // dise vrai (sinon deux répondeurs du jour sur des leads d'hier laissaient
  // les tuiles à zéro).
  const statsQ = useStatsProspection({
    ...filtresEquipe,
    ...plagePeriodeCrm(segment, new Date()),
    base: "activite",
  }, actif);
  const stats = statsQ.data;
  const chargement = statsQ.isPending;
  // Changement de période : les chiffres d'avant restent, atténués.
  const perime = statsQ.isPlaceholderData;
  // EN PANNE, UN TIRET ET JAMAIS UN ZÉRO : un zéro est un chiffre, il disait
  // « personne n'a appelé » sur une requête échouée. Même tiret que les tuiles sans
  // valeur de la conformité.
  const valeur = (lire: (s: NonNullable<typeof stats>) => string) => (stats ? lire(stats) : "-");

  return (
    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
      <StatCard label="Appelés" value={valeur((s) => nombreGroupe(s.appeles, 0))} icon={PhoneCall} badge={PASTILLE_NEUTRE} chargement={chargement} perime={perime} />
      <StatCard label="Décrochés" value={valeur((s) => `${nombreGroupe(s.decroches, 0)} (${pourcentage(s.taux_decroche_pct, 0)})`)} icon={Phone} badge={PASTILLE_NEUTRE} chargement={chargement} perime={perime} />
      <StatCard label="RDV pris" value={valeur((s) => `${nombreGroupe(s.rdv_pris, 0)} (${pourcentage(s.taux_rdv_pct, 0)})`)} icon={CalendarCheck} badge={PASTILLE_NEUTRE} chargement={chargement} perime={perime} />
    </div>
  );
}
