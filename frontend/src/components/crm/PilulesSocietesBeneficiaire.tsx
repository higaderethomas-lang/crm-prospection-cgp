/**
 * Les sociétés dont cette personne est BÉNÉFICIAIRE EFFECTIF, en tête de sa
 * fiche.
 *
 * Même place et même idiome que les sociétés du dirigeant et que la bascule
 * de foyer : une bascule entre fiches doit rester atteignable depuis toutes
 * les sections.
 *
 * LE MOT COMPTE : « Bénéficiaire effectif » et non le seul nom. Sans lui, la
 * pilule se lit comme une société DIRIGÉE, ce qui n'est ni le même lien ni
 * la même conformité.
 *
 * `idsSocietesDirigees` EXCLUT de cette rangée ce que la rangée du dessus
 * montre déjà (le dirigeant naît bénéficiaire effectif de sa propre
 * société) : sans ce filtre, sa société apparaît
 * deux fois, une fois nue et une fois marquée « Bénéficiaire effectif ». La
 * donnée servie par l'API reste complète, c'est ici, à l'affichage, qu'on ne
 * répète pas ce qui est déjà montré.
 *
 * Muette quand la liste, une fois filtrée, est vide : une rangée vide en
 * tête de fiche se lit comme un chargement qui n'aboutit pas. C'est le cas
 * courant d'un dirigeant sans autre société que la sienne.
 */
import { useQuery } from "@tanstack/react-query";
import { Building2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { listerSocietesBeneficiaire } from "@/lib/api-base-client";

export function PilulesSocietesBeneficiaire({
  personneId, prenom, onOuvrir, idsSocietesDirigees = [],
}: {
  personneId: string;
  /** Sur l'écran d'un foyer : le membre bénéficiaire, nommé sur la pilule. */
  prenom?: string;
  onOuvrir: (societeId: string) => void;
  /** Les sociétés déjà montrées par la rangée du dessus (celles que la
   *  personne dirige) : elles ne se répètent pas ici. */
  idsSocietesDirigees?: string[];
}) {
  const societes = useQuery({
    queryKey: ["personne", personneId, "societes-beneficiaire"],
    queryFn: () => listerSocietesBeneficiaire(personneId),
    enabled: !!personneId,
  });
  const dejaMontrees = new Set(idsSocietesDirigees);
  const lignes = (societes.data ?? []).filter((s) => !dejaMontrees.has(s.id));
  if (lignes.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-3">
      {lignes.map((societe) => (
        <Button
          key={societe.id}
          variant="outline"
          size="sm"
          className="h-8 max-w-full gap-1.5 text-xs"
          title={societe.nom}
          onClick={() => onOuvrir(societe.id)}
        >
          <Building2 className="h-3.5 w-3.5" />
          <span className="text-muted-foreground">Bénéficiaire effectif{prenom ? ` (${prenom})` : ""}</span>
          <span className="min-w-0 truncate font-medium">{societe.nom}</span>
        </Button>
      ))}
    </div>
  );
}
