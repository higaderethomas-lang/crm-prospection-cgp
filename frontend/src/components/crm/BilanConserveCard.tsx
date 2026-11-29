/**
 * Le bilan que le foyer n'a PAS retenu.
 *
 * Quand deux personnes d'un même foyer avaient chacune un bilan rempli, le
 * conseiller désigne celui qui fait foi. L'autre n'est ni supprimé ni
 * écrasé : il reste sur sa propre ligne, plus jamais réécrite. Cette carte
 * est le seul endroit d'où on le relit (`GET .../fiche-patrimoniale?
 * propre=true`), et elle n'apparaît que là où il y a quelque chose à
 * relire.
 *
 * LECTURE SEULE, sans exception : le bilan travaillé est celui du foyer.
 * Rendre celui-ci modifiable recréerait les deux bilans divergents que le
 * lot supprime.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Archive, Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { lireFichePatrimoniale } from "@/lib/api";
import { messageErreur } from "@/lib/erreurs";
import { euros, montantEnNombre } from "@/lib/formats";
import { passifDuBilan, projeterCreditsHistoriques, type Credit } from "@/lib/bilan-credits";
import { patrimoineFinancier, taxesFoncieresDuFoyer, type BlocPlacement } from "@/lib/bilan-patrimoine";
import { quotePartSociete } from "@/lib/groupe-societes";

/** Le lecteur de la fiche (`parseNum`, soit `montantEnNombre`) : un champ du
 *  bilan est du texte libre jamais validé, un montant illisible vaut zéro, et
 *  « 1.250.000 » vaut 1 250 000. */
const nombre = (valeur: unknown) => montantEnNombre(String(valeur ?? ""));

type Ligne = { libelle: string; montant: number };

/** Un montant du bilan : la somme de ses TROIS cases (la commune sous son
 *  nom historique plus une par membre). Sur un bilan conservé ancien, les
 *  deux cases de membre sont absentes et la somme vaut l'ancien scalaire. */
const montant = (donnees: Record<string, unknown>, champ: string) =>
  nombre(donnees[champ]) +
  nombre(donnees[`${champ}Personne1`]) +
  nombre(donnees[`${champ}Personne2`]);

/** Les totaux du bilan conservé, et rien de plus : il s'agit de savoir ce
 *  qu'il portait, pas de rejouer le formulaire de quatre-vingts champs. */
export function resumeBilanConserve(donnees: Record<string, unknown>): Ligne[] {
  const liste = (cle: string): Record<string, unknown>[] => {
    const valeur = donnees[cle];
    return Array.isArray(valeur) ? (valeur as Record<string, unknown>[]) : [];
  };
  const somme = (cle: string, champ: string) =>
    liste(cle).reduce((total, ligne) => total + nombre(ligne[champ]), 0);
  return [
    { libelle: "Patrimoine immobilier", montant: somme("biensImmobiliers", "valeur") },
    {
      libelle: "Patrimoine financier",
      /* La définition unique (placements alternatifs compris). */
      montant: patrimoineFinancier(
        liste("placementsFinanciers") as { bloc?: BlocPlacement; type?: string; encours?: string }[],
        montant(donnees, "liquidites"), nombre,
      ),
    },
    {
      /* Le patrimoine professionnel est une LISTE de sociétés.
         Les trois anciennes cases se lisent toujours : un bilan conservé
         n'est plus jamais rouvert, donc jamais converti, et il peut porter
         l'ancienne forme pour toujours. Les deux ne se cumulent pas sur une
         même fiche, la conversion vide les cases en même temps qu'elle
         crée la ligne. */
      libelle: "Société",
      /* La QUOTE-PART, pas la valorisation entière : le même
         calcul que la fiche et le bilan signé, sinon un bilan conservé
         disait un patrimoine que le foyer n'a jamais eu. */
      montant:
        liste("societes").reduce((total, societe) => total + quotePartSociete(societe), 0)
        + montant(donnees, "valorisationSociete")
        // Les AGA et BSPCE, comme la fiche.
        + somme("titresAttribues", "valeur"),
    },
    {
      libelle: "Crédits en cours",
      /* Le passif de la fiche : les
         crédits du bloc 9.1, ceux d'avant à défaut, et la case d'un bien
         qu'aucun crédit au capital restant dû connu ne finance. */
      montant: passifDuBilan(
        liste("credits").length > 0
          ? (liste("credits") as unknown as Credit[])
          : projeterCreditsHistoriques(liste("creditsEnCours") as Parameters<typeof projeterCreditsHistoriques>[0]),
        liste("biensImmobiliers") as { creditRestant?: string }[],
      ),
    },
    {
      libelle: "Charges annuelles",
      montant:
        nombre(donnees.impotRevenu) + taxesFoncieresDuFoyer(donnees, (m) => nombre(m)) +
        montant(donnees, "chargesEmprunt") + montant(donnees, "loyerCharges") +
        montant(donnees, "pensionsAlimentaires") + montant(donnees, "autresCharges") +
        // Sans les anciens dons, comme `CHARGES_RECURRENTES` : ils relèvent
        // de Fiscalité.
        montant(donnees, "salariesDomicile") + montant(donnees, "prevoyanceCharges"),
    },
    { libelle: "Revenu fiscal de référence", montant: nombre(donnees.revenuFiscalReference) },
  ].filter((ligne) => ligne.montant !== 0);
}

export function BilanConserveCard({ personneId }: { personneId: string }) {
  const [ouvert, setOuvert] = useState(false);
  const conserve = useQuery({
    queryKey: ["personnes", personneId, "fiche-patrimoniale", "propre"] as const,
    queryFn: () => lireFichePatrimoniale(personneId, { propre: true }),
    enabled: ouvert,
  });
  const lignes = conserve.data
    ? resumeBilanConserve(conserve.data.donnees as Record<string, unknown>)
    : [];

  return (
    <Card className="marque-card border-muted-foreground/20">
      <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
        <div className="flex min-w-0 items-start gap-2">
          <Archive className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
        </div>
        {/* PAS UN `<button>` NATIF : la
            carte vit dans le `fieldset` de lecture seule du bilan, qui
            désactive tout bouton qu'il contient, et le responsable
            conformité ne pouvait plus relire ce bilan. Ouvrir n'écrit rien. */}
        <Button asChild size="sm" variant="outline" className="h-8 shrink-0 text-xs">
          <span
            role="button"
            tabIndex={0}
            onClick={() => setOuvert(true)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                setOuvert(true);
              }
            }}
          >
            Ouvrir le bilan conservé
          </span>
        </Button>
      </CardContent>

      <Dialog open={ouvert} onOpenChange={setOuvert}>
        <DialogContent aria-describedby={undefined}>
          <DialogHeader>
            <DialogTitle>Bilan conservé</DialogTitle>
          </DialogHeader>
          {conserve.isPending && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 animate-spin" />
              Chargement…
            </p>
          )}
          {conserve.isError && (
            <p className="text-sm text-destructive">
              {messageErreur(conserve.error, "Lecture impossible.")}
            </p>
          )}
          {conserve.data && lignes.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Ce bilan ne porte aucun montant.
            </p>
          )}
          {lignes.map((ligne) => (
            <div
              key={ligne.libelle}
              className="flex items-center justify-between rounded-md bg-muted/30 px-3 py-2"
            >
              <span className="text-sm">{ligne.libelle}</span>
              <span className="text-sm font-medium">
                {euros(ligne.montant)}
              </span>
            </div>
          ))}
        </DialogContent>
      </Dialog>
    </Card>
  );
}
