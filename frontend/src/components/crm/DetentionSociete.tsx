/**
 * QUI DÉTIENT cette société, et à quelle hauteur : le lien principal, et les
 * autres en parallèle.
 *
 * Cas type : une SCI a besoin de deux associés, la holding en détient 95 %
 * et la personne physique 5 % en direct. Un seul menu « Détenue par » ne savait dire
 * qu'un associé ; le second se perdait, et le schéma dessinait une flèche
 * là où il en fallait deux.
 *
 * UN COMPOSANT, DEUX PLACES : le formulaire de la société (la détention fait
 * partie de sa création) et le tableau de synthèse devenu éditable.
 * Deux éditeurs de la même liste auraient fini par ne plus offrir les mêmes
 * détenteurs, et l'un aurait accepté le cycle que l'autre refuse.
 *
 * Chaque lien : un menu (en direct, ou une société DÉJÀ créée, hors cycle)
 * et son pourcentage. Le premier lien est le couple `detenuPar` / `parts`
 * que toutes les fiches portent ; les suivants vivent dans
 * `autresDetenteurs`. Le total s'affiche dès qu'il y a deux liens : c'est
 * lui que le conseiller vérifie (« 95 + 5, ça fait bien 100 »).
 */
import { Plus, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { pourcentage } from "@/lib/formats";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  DETENTION_DIRECTE, detentionsDe, detenteursPossibles, partsTotales,
  type Detention,
} from "@/lib/groupe-societes";
import type { SocietePro } from "@/pages/FicheClient";

/** La société recomposée à partir de ses liens : le premier redevient le
 *  couple principal, le reste la liste complémentaire. Une liste vide ne
 *  s'écrit pas : une fiche d'avant n'a pas la clé, et n'a pas à la gagner
 *  pour un lien qu'elle n'a jamais eu. */
function poserDetentions(societe: SocietePro, liens: Detention[]): SocietePro {
  const [principal, ...autres] = liens.length > 0 ? liens : [{ detenuPar: "", parts: "" }];
  const recomposee: SocietePro = {
    ...societe, detenuPar: principal.detenuPar, parts: principal.parts,
  };
  if (autres.length > 0 || societe.autresDetenteurs !== undefined) {
    recomposee.autresDetenteurs = autres;
  }
  return recomposee;
}

function libellePourcentage(total: number): string {
  return pourcentage(total, Number.isInteger(total) ? 0 : 2);
}

export function DetentionSociete({
  societes, rang, onChange, compact = false, nomDirect = "",
}: {
  societes: SocietePro[];
  /** Le rang de la société éditée dans la liste : c'est par lui que les
   *  détenteurs possibles s'excluent (elle-même, ses descendantes). */
  rang: number;
  onChange: (societe: SocietePro) => void;
  /** Dans une cellule de tableau : contrôles plus bas, sans libellés. */
  compact?: boolean;
  /** QUI « en direct » désigne pour cette société : le membre que sa
   *  pastille désigne, ou le foyer (même libellé « En direct (...) »
   *  qu'au serveur). Vide : « En direct » seul. */
  nomDirect?: string;
}) {
  const societe = societes[rang];
  if (!societe) return null;
  const liens = detentionsDe(societe);
  const candidats = detenteursPossibles(societes, rang);
  const nomSociete = societe.nom || `Société ${rang + 1}`;
  const hauteur = compact ? "h-7" : "h-9";

  const poser = (indice: number, lien: Partial<Detention>) =>
    onChange(poserDetentions(
      societe, liens.map((l, idx) => (idx === indice ? { ...l, ...lien } : l)),
    ));
  const retirer = (indice: number) =>
    onChange(poserDetentions(societe, liens.filter((_, idx) => idx !== indice)));
  const ajouter = () =>
    onChange(poserDetentions(societe, [...liens, { detenuPar: "", parts: "" }]));

  const total = partsTotales(societe);

  return (
    <div className="space-y-1.5">
      {liens.map((lien, indice) => (
        <div key={indice} className={`flex items-center ${compact ? "gap-1.5" : "gap-2"}`}>
          <Select
            value={lien.detenuPar || DETENTION_DIRECTE}
            onValueChange={(v) => poser(indice, { detenuPar: v === DETENTION_DIRECTE ? "" : v })}
          >
            <SelectTrigger
              className={`${hauteur} ${compact ? "text-xs min-w-[8.5rem]" : "text-sm flex-1"}`}
              aria-label={`Détenteur ${indice + 1} de ${nomSociete}`}
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={DETENTION_DIRECTE}>
                {nomDirect.trim() ? `En direct (${nomDirect.trim()})` : "En direct"}
              </SelectItem>
              {candidats.map((autre) => (
                <SelectItem key={autre.id} value={autre.id!}>{autre.nom || "Société sans nom"}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Input
            value={lien.parts}
            onChange={(e) => poser(indice, { parts: e.target.value })}
            placeholder="%"
            inputMode="decimal"
            aria-label={`Part du détenteur ${indice + 1} de ${nomSociete}`}
            className={`${hauteur} ${compact ? "w-16 px-2 text-xs md:text-xs" : "w-20"} text-right tabular-nums`}
          />
          {/* Le lien principal ne se retire pas : « en direct, sans part »
              est déjà son état vide. Un second lien, lui, s'enlève. */}
          {indice > 0 ? (
            <Button
              type="button" size="icon" variant="ghost"
              className={`${compact ? "h-6 w-6" : "h-7 w-7"} shrink-0 text-muted-foreground`}
              aria-label={`Retirer le détenteur ${indice + 1} de ${nomSociete}`}
              onClick={() => retirer(indice)}
            >
              <X className="h-3.5 w-3.5" />
            </Button>
          ) : (
            <span className={`${compact ? "h-6 w-6" : "h-7 w-7"} shrink-0`} aria-hidden="true" />
          )}
        </div>
      ))}
      {/* Les deux libellés ne se coupent PAS en milieu de mot : serrés dans
          une cellule de tableau, ils se cassaient en deux lignes chacun
          (« Ajouter un autre / détenteur »). Ils restent entiers et le total
          passe à la ligne quand la colonne ne les tient plus tous les deux. */}
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
        <button
          type="button"
          onClick={ajouter}
          className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1 whitespace-nowrap"
        >
          <Plus className="h-3 w-3 shrink-0" />Ajouter un autre détenteur
        </button>
        {liens.length > 1 && total !== null && (
          <span
            className={`text-xs tabular-nums whitespace-nowrap ${total > 100 ? "text-destructive" : "text-muted-foreground"}`}
          >
            Total détenu : {libellePourcentage(total)}
          </span>
        )}
      </div>
    </div>
  );
}
