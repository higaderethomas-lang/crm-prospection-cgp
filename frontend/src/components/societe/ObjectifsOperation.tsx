/**
 * LES OBJECTIFS DE L'OPÉRATION (fiche société).
 *
 * Sorti de `FicheSociete.tsx` avec la découpe en onglets.
 *
 * PAS DE LISTE À COCHER NI DE CHAMP « AUTRE » : seulement « Ajouter un
 * objectif ». Ils faisaient double emploi
 * avec le tableau du dessous, qui propose déjà les mêmes libellés (le menu
 * de chaque ligne) et une saisie libre (« Autre » en fin de menu) : deux
 * façons de retenir un objectif, sans horizon ni montant sur la première.
 * Un seul mécanisme désormais, le même que la personne physique.
 *
 * Une fiche déjà cochée ne perd rien : `reprendreDonnees` reprend les cases
 * et l'« Autre » dans le tableau (`donnees.ts`).
 */
import { Target } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { TableauObjectifs } from "@/components/commun/TableauObjectifs";
import { BoutonAjouter } from "@/components/commun/BoutonAjouter";
import { objectifVierge } from "@/lib/objectifs";

import { Champ } from "./champs";
import { OBJECTIFS_CONTRAT, type ProprietesCarte } from "./donnees";

export function ObjectifsOperation({ donnees, poser }: ProprietesCarte) {
  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        {/* LE MÊME « AJOUTER » QUE LA FICHE PERSONNE : dans l'en-tête, à
            droite du titre, et le même état
            vide (celui du tableau). La rangée propre au tableau et « Aucun
            objectif retenu. » sont partis. */}
        <div className="flex items-center justify-between gap-3">
          <CardTitle className="typo-card-title flex items-center gap-2">
            <Target className="h-4 w-4 text-accent" />Objectifs de l'opération
          </CardTitle>
          <BoutonAjouter
            aria-label="Ajouter un objectif"
            onClick={() => poser("objectifsOperation", [...donnees.objectifsOperation, objectifVierge()])}
          />
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {/* LES OBJECTIFS RETENUS, EN TABLEAU. Une ligne unique « objectif
            n° 1 retenu, horizon, montant » n'en porterait qu'un : chaque
            objectif a son horizon, et une société qui place à cinq ans en
            distribution et à dix en capitalisation a deux objectifs, pas
            un. Même tableau que la personne physique.

            PAS DE PART DE TRÉSORERIE ENGAGÉE : elle se déduit de la
            trésorerie totale de la situation financière et du montant de la ligne. */}
        <TableauObjectifs
          lignes={donnees.objectifsOperation}
          onChange={(lignes) => poser("objectifsOperation", lignes)}
          propositions={OBJECTIFS_CONTRAT}
        />
        <Champ label="Dans les mots du client">
          <Textarea value={donnees.motsDuClient} onChange={(e) => poser("motsDuClient", e.target.value)} rows={3} className="text-sm" />
        </Champ>
      </CardContent>
    </Card>
  );
}
