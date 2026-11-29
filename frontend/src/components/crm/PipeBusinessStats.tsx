/** Bandeau des totaux du pipe, onglets Prospects et Pipe commercial. */
import { Euro, Repeat, ArrowLeftRight, UserCheck } from "lucide-react";
import { PASTILLE_NEUTRE, StatCard } from "@/components/crm/StatCard";
import { montantCompact, nombreGroupe } from "@/lib/formats";
import type { KanbanTotaux } from "@/lib/api-types";

export function PipeBusinessStats({ totaux, chargement, perime }: {
  totaux?: KanbanTotaux;
  chargement: boolean;
  /** Les totaux affichés sont ceux de la requête précédente. */
  perime?: boolean;
}) {
  // Une colonne sous 400 px : à 375, deux colonnes de 158 px coupaient
  // « PP ANNUALISÉE » au milieu du mot.
  return (
    <div className="grid grid-cols-1 min-[400px]:grid-cols-2 md:grid-cols-4 gap-3">
      <StatCard label="Prime unique" value={montantCompact(totaux?.montant_pu ?? 0)} icon={Euro} badge={PASTILLE_NEUTRE} chargement={chargement} perime={perime} />
      <StatCard label="PP annualisée" value={montantCompact(totaux?.montant_pp_annualise ?? 0)} icon={Repeat} badge={PASTILLE_NEUTRE} chargement={chargement} perime={perime} />
      <StatCard label="Produits structurés" value={montantCompact(totaux?.montant_ps ?? 0)} icon={ArrowLeftRight} badge={PASTILLE_NEUTRE} chargement={chargement} perime={perime} />
      {/* `nb_contrats` compte des personnes chiffrées, pas des contrats : le
          libellé dit ce que compte le champ. */}
      <StatCard label="Prospects avec business" value={nombreGroupe(totaux?.nb_contrats ?? 0, 0)} icon={UserCheck} badge={PASTILLE_NEUTRE} chargement={chargement} perime={perime} />
    </div>
  );
}
