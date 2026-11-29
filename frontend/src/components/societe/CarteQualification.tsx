/**
 * Bloc 02 du PDF : LA QUALIFICATION DE LA SOCIÉTÉ, qui se SAISIT ici (pas dans le
 * bilan personnel). L'étiquette « Patrimoine professionnel » la saisit aussi
 * (`AuditSociete`) : ce qui est écrit d'un côté se lit de l'autre.
 *
 * Le stockage ne bouge pas : ces champs vivent sur la ligne `societes[]` du
 * bilan du dirigeant, celle que lisent le bilan imprimé et les revenus. `poser`
 * corrige cette ligne, et elle seule. La détention se règle dans « Sociétés
 * rattachées », la rémunération dans « Revenus » : deux chiffres lus ici, jamais
 * saisis deux fois.
 */
import { Building2 } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import ChampMontant from "@/components/commun/ChampMontant";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { euros, pourcentage } from "@/lib/formats";
import { partsTotales } from "@/lib/groupe-societes";
import { statutSocialCourt, type SocietePro } from "@/pages/FicheClient";

import { ChampFormeJuridique } from "./ChampFormeJuridique";
import { Champ, Lignes, Rangee } from "./champs";
import { NATURES_SOCIETE, parseNum, type SocieteAudit } from "./donnees";

export function CarteQualification({ societeAudit, nomDetenteur, poser }: {
  societeAudit: SocieteAudit | undefined;
  nomDetenteur: string;
  poser: <K extends keyof SocieteAudit>(cle: K, valeur: SocieteAudit[K]) => void;
}) {
  /* Sans ligne d'audit, la fiche monte `SansLigneAudit` à la place : une simple
     phrase ici serait une impasse, sans geste. */
  if (!societeAudit) return null;

  const texte = (cle: keyof SocieteAudit) => String(societeAudit[cle] ?? "");
  const champTexte = (cle: keyof SocieteAudit, label: string, placeholder?: string) => (
    <Champ label={label}>
      <Input
        value={texte(cle)} placeholder={placeholder} className="h-9"
        onChange={(e) => poser(cle, e.target.value as never)}
      />
    </Champ>
  );
  const champMontant = (cle: keyof SocieteAudit, label: string) => (
    <Champ label={label}>
      <ChampMontant
        value={texte(cle)} placeholder="€" className="h-9"
        onChange={(montant) => poser(cle, montant as never)}
      />
    </Champ>
  );

  const detention = partsTotales(societeAudit as SocietePro);
  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <Building2 className="h-4 w-4 text-accent" />Qualification
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <Rangee>
          {champTexte("activite", "Activité de l'entreprise")}
          <Champ label="Nature réelle de la société">
            <Select value={texte("nature")} onValueChange={(v) => poser("nature", v)}>
              <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
              <SelectContent>
                {NATURES_SOCIETE.map((n) => <SelectItem key={n.cle} value={n.cle}>{n.libelle}</SelectItem>)}
              </SelectContent>
            </Select>
          </Champ>
          <Champ label="Forme juridique">
            <ChampFormeJuridique value={texte("forme")} onChange={(forme) => poser("forme", forme)} />
          </Champ>
          {champMontant("valorisation", "Valorisation estimée")}
          {champTexte("siret", "SIRET (14 chiffres)")}
          {champTexte("banquePrincipale", "Banque principale")}
        </Rangee>
        <Rangee>
          {champTexte("siegeAdresse", "Siège - n° et rue")}
          {champTexte("siegeCodePostal", "Code postal")}
          {champTexte("siegeCommune", "Commune")}
          {champTexte("dateCreation", "Date de création")}
          {champTexte("dateCloture", "Date de clôture (jour et mois)", "31/12")}
          {champTexte("mandatExerce", "Mandat exercé (facultatif)")}
        </Rangee>
        {/* Le volet holding ne s'affiche que sur une holding, ou s'il porte
            déjà un chiffre : une société requalifiée garde ses valeurs. */}
        {(societeAudit.nature === "holding" || [
          societeAudit.holdingRevenusCommerciaux, societeAudit.holdingRevenusDividendes,
          societeAudit.holdingPartCommerciale,
        ].some((v) => (v ?? "").trim() !== "")) && (
          <div className="space-y-2">
            <p className="text-xs font-medium text-muted-foreground">Si holding</p>
            <Rangee>
              {champMontant("holdingRevenusCommerciaux", "Revenus d'activité commerciale directe (N-1)")}
              {champMontant("holdingRevenusDividendes", "Revenus de dividendes (N-1)")}
              {champTexte("holdingPartCommerciale", "Part commerciale (% du CA)")}
            </Rangee>
          </div>
        )}
        <Champ label="Ce que la société fait remonter">
          <Textarea
            value={texte("remontees")} rows={3} className="text-sm"
            onChange={(e) => poser("remontees", e.target.value)}
          />
        </Champ>
        <Lignes valeurs={[
          /* TOUS les liens : 95 % par la holding et 5 % en direct font 100 %,
             comme le tableau du dirigeant et « Parties prenantes ». */
          ["Détention", detention === null ? undefined : pourcentage(detention, Number.isInteger(detention) ? 0 : 2)],
          ["Détenue par", nomDetenteur],
          ["Statut social", societeAudit.statutSocialDirigeant],
          /* Sous « Aucun », un montant resté dans la case ne compte pas (A6) :
             le tableau du dirigeant le tait, le bilan imprime « - » (P2-05). */
          ["Rémunération", societeAudit.remunerationDirigeant
            && statutSocialCourt(societeAudit.statutSocialDirigeant) !== "Aucun"
            ? euros(parseNum(societeAudit.remunerationDirigeant)) : undefined],
          ["Dividendes perçus", societeAudit.dividendesPercus
            && euros(parseNum(societeAudit.dividendesPercus))],
        ]} />
      </CardContent>
    </Card>
  );
}
