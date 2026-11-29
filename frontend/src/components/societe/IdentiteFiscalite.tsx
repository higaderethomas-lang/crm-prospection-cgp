/**
 * COMPLÉMENTS D'IDENTIFICATION ET QUALIFICATION FISCALE.
 *
 * Sorti de `FicheSociete.tsx` avec la découpe en onglets.
 * Il SAISIT : ces champs se stockent sur la société, l'assureur les exige et
 * la découverte ne les collecte pas.
 */
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PucesOuiNon } from "@/components/commun/PucesOuiNon";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";

import { Champ, Rangee } from "./champs";
import {
  IMPOSITION_ASSOCIES, REGIMES_FISCAUX, type ProprietesCarte,
} from "./donnees";

export function IdentiteFiscalite({ donnees, poser }: ProprietesCarte) {
  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title">
          Compléments d'identification et qualification fiscale
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <Rangee>
          <Champ label="Code APE"><Input value={donnees.codeApe} onChange={(e) => poser("codeApe", e.target.value)} className="h-9" /></Champ>
          <Champ label="Effectif"><Input value={donnees.effectif} onChange={(e) => poser("effectif", e.target.value)} className="h-9" /></Champ>
          <Champ label="Téléphone de la société"><Input value={donnees.telephone} onChange={(e) => poser("telephone", e.target.value)} className="h-9" /></Champ>
        </Rangee>
        <Rangee>
          <Champ label="Email de la société"><Input value={donnees.email} onChange={(e) => poser("email", e.target.value)} className="h-9" /></Champ>
          <Champ label="Agissant en qualité de"><Input value={donnees.qualiteRepresentant} onChange={(e) => poser("qualiteRepresentant", e.target.value)} className="h-9" /></Champ>
        </Rangee>
        <Champ label="Objet social">
          <Textarea value={donnees.objetSocial} onChange={(e) => poser("objetSocial", e.target.value)} rows={2} className="text-sm" />
        </Champ>
        <Rangee>
          {/* En puces Oui / Non, comme ailleurs. */}
          <PucesOuiNon libelle="Statuts : objet « placement » présent ?" valeur={donnees.objetPlacementPresent} surChange={(v) => poser("objetPlacementPresent", v)} />
          <PucesOuiNon libelle="Pouvoirs statutaires suffisants ?" valeur={donnees.pouvoirsSuffisants} surChange={(v) => poser("pouvoirsSuffisants", v)} />
        </Rangee>
        <Champ label="Régime fiscal et nature de la PM">
          <Select value={donnees.regimeFiscal} onValueChange={(v) => poser("regimeFiscal", v)}>
            <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
            <SelectContent>
              {REGIMES_FISCAUX.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}
            </SelectContent>
          </Select>
        </Champ>
        {/* La question ne se pose QUE sur une translucide : l'afficher
            toujours ferait chercher une réponse qui n'existe pas. */}
        {donnees.regimeFiscal.includes("translucide") && (
          <Champ label="Si translucide">
            <Select value={donnees.impositionAssocies} onValueChange={(v) => poser("impositionAssocies", v)}>
              <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
              <SelectContent>
                {IMPOSITION_ASSOCIES.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}
              </SelectContent>
            </Select>
          </Champ>
        )}
      </CardContent>
    </Card>
  );
}
