/**
 * LA PRÉVOYANCE, PAR PERSONNE : un axe d'accompagnement
 * clé pour les professions libérales et les dirigeants. Couvert ou non ; si
 * oui, assureur, cotisation et garanties ; dans tous les cas, ce que le
 * conseiller en fera : à auditer, ou à proposer.
 *
 * Une ligne par personne dans `prevoyances`, clé COMMUNE au foyer : `attribution`
 * nomme le membre, ancrée comme celle d'un bien (`TABLEAUX_ATTRIBUES`).
 */
import { ShieldCheck } from "lucide-react";

import ChampMontant from "@/components/commun/ChampMontant";
import { Champ, RangeeSouple } from "@/components/societe/champs";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";

export type LignePrevoyance = {
  attribution: string;
  couvert?: "" | "oui" | "non";
  assureur?: string;
  cotisationMensuelle?: string;
  deces?: boolean;
  incapacite?: boolean;
  indemnitesJournalieres?: string;
  invalidite?: boolean;
  statut?: "" | "a_auditer" | "a_proposer";
};

export function BlocPrevoyance({ personnes, lignes, onChange }: {
  personnes: { cle: string; libelle: string }[];
  lignes: LignePrevoyance[];
  onChange: (lignes: LignePrevoyance[]) => void;
}) {
  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-accent" />Prévoyance
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {personnes.map((personne) => {
          const ligne = lignes.find((l) => l.attribution === personne.cle) ?? { attribution: personne.cle };
          const poser = (patch: Partial<LignePrevoyance>) => {
            const corrigee = { ...ligne, ...patch };
            onChange(lignes.some((l) => l.attribution === personne.cle)
              ? lignes.map((l) => (l.attribution === personne.cle ? corrigee : l))
              : [...lignes, corrigee]);
          };
          return (
            <div key={personne.cle} className="space-y-3 rounded-lg border p-4">
              <p className="text-sm font-medium">{personne.libelle}</p>
              <RangeeSouple>
                <Champ label="Couvert">
                  <Select value={ligne.couvert ?? ""} onValueChange={(v) => poser({ couvert: v as LignePrevoyance["couvert"] })}>
                    <SelectTrigger className="h-9 text-sm" aria-label={`Couverture de ${personne.libelle}`}><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="oui">Oui</SelectItem>
                      <SelectItem value="non">Non</SelectItem>
                    </SelectContent>
                  </Select>
                </Champ>
                {ligne.couvert === "oui" && (
                  <>
                    <Champ label="Assureur">
                      <Input value={ligne.assureur ?? ""} onChange={(e) => poser({ assureur: e.target.value })} className="h-9" />
                    </Champ>
                    <Champ label="Cotisation mensuelle (€)">
                      <ChampMontant value={ligne.cotisationMensuelle ?? ""} onChange={(m) => poser({ cotisationMensuelle: m })} className="h-9" />
                    </Champ>
                  </>
                )}
                <Champ label="Statut">
                  <Select value={ligne.statut ?? ""} onValueChange={(v) => poser({ statut: v as LignePrevoyance["statut"] })}>
                    <SelectTrigger className="h-9 text-sm" aria-label={`Statut de la prévoyance de ${personne.libelle}`}><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="a_auditer">À auditer</SelectItem>
                      <SelectItem value="a_proposer">À proposer</SelectItem>
                    </SelectContent>
                  </Select>
                </Champ>
              </RangeeSouple>
              {ligne.couvert === "oui" && (
                <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                  <label className="flex items-center gap-2 text-sm">
                    <Checkbox checked={ligne.deces ?? false} onCheckedChange={(v) => poser({ deces: !!v })} />Décès
                  </label>
                  <label className="flex items-center gap-2 text-sm">
                    <Checkbox checked={ligne.incapacite ?? false} onCheckedChange={(v) => poser({ incapacite: !!v })} />Incapacité
                  </label>
                  {ligne.incapacite && (
                    <span className="flex items-center gap-2 text-sm text-muted-foreground">
                      <ChampMontant
                        aria-label={`Indemnités journalières de ${personne.libelle}`}
                        value={ligne.indemnitesJournalieres ?? ""}
                        onChange={(m) => poser({ indemnitesJournalieres: m })} className="h-8 w-32 text-sm"
                        unite="€/jour"
                      />
                    </span>
                  )}
                  <label className="flex items-center gap-2 text-sm">
                    <Checkbox checked={ligne.invalidite ?? false} onCheckedChange={(v) => poser({ invalidite: !!v })} />Invalidité
                  </label>
                </div>
              )}
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}
