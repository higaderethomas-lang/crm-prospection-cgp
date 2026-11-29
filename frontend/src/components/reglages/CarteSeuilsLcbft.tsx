/**
 * Les seuils de la vigilance renforcée LCB-FT : ils évoluent, la conformité
 * doit pouvoir les régler.
 *
 * Réglés PAR CABINET par la conformité (titulaire ou pilotage de la conformité,
 * garde 403 sur le PUT). Seules les valeurs changées partent au serveur : un
 * seuil recalibré dans le code continue de rattraper les cabinets qui ne l'ont
 * pas touché. PPE, non-résident, remboursement d'avance et rachat précoce
 * déclenchent dès le premier euro : ce sont des règles, ils ne se règlent pas.
 */
import { useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { MarqueToutLeCabinet } from "@/components/reglages/MarqueToutLeCabinet";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import ChampDecimal from "@/components/commun/ChampDecimal";
import { Label } from "@/components/ui/label";
import { messageErreur } from "@/lib/erreurs";
import { enSurchargesPlates } from "@/lib/surcharges-cabinet";
import { noteHorsBornes } from "@/lib/bornes";
import { useEnregistrerSeuilsLcbft, useSeuilsLcbft } from "@/hooks/useReglages";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { BoutonEnregistrer } from "@/components/commun/ActionsCommunes";

export function CarteSeuilsLcbft() {
  const { data, isLoading, isError, error, refetch } = useSeuilsLcbft();
  const modifiable = data?.modifiable === true;
  const enregistrerM = useEnregistrerSeuilsLcbft();
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const [initiales, setInitiales] = useState<Record<string, string>>({});
  const { compteRendu, fait, refus } = useCompteRendu();

  useEffect(() => {
    if (!data) return;
    const valeurs = Object.fromEntries(data.seuils.map((s) => [s.cle, String(s.valeur ?? "")]));
    setSaisies(valeurs);
    setInitiales(valeurs);
  }, [data]);

  const libelles = Object.fromEntries((data?.seuils ?? []).map((s) => [s.cle, s.libelle]));

  const enregistrer = async () => {
    const surcharges = enSurchargesPlates(saisies, initiales);
    if (Object.keys(surcharges).length === 0) {
      fait("Aucun seuil modifié.");
      return false;
    }
    try {
      await enregistrerM.mutateAsync(surcharges);
    } catch (e) {
      refus(e, "L'enregistrement des seuils a échoué.", libelles);
      return false;
    }
  };

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex min-h-6 flex-wrap items-center gap-2">
          <ShieldAlert className="h-4 w-4 shrink-0 text-accent" />
          <CardTitle className="typo-card-title">Seuils de vigilance LCB-FT</CardTitle>
          <MarqueToutLeCabinet cabinetNom={data?.cabinet_nom} />
        </div>
        <CompteRendu valeur={compteRendu} className="pt-1" />
      </CardHeader>
      <CardContent className="space-y-4">
        {isLoading ? (
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement des seuils…</span>
            <Skeleton className="h-4 w-full max-w-sm" />
            <Skeleton className="h-4 w-2/3 max-w-xs" />
          </div>
        ) : isError ? (
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-destructive">
              {messageErreur(error, "Les seuils n'ont pas pu être chargés.")}
            </p>
            <Button variant="outline" size="sm" onClick={() => void refetch()}>Réessayer</Button>
          </div>
        ) : (
          <>
            <p className="text-xs text-muted-foreground">
              PPE, non-résident, remboursement d'avance et rachat dans les douze mois déclenchent
              dès le premier euro : ils ne se règlent pas.
            </p>
            <div className="grid gap-x-6 gap-y-4 sm:grid-cols-2 xl:grid-cols-3">
              {(data?.seuils ?? []).map((seuil) => {
                const note = noteHorsBornes(saisies[seuil.cle], seuil.min, seuil.max);
                return (
                  <div key={seuil.cle} className="flex h-full flex-col gap-1.5">
                    <Label htmlFor={`seuil-lcbft-${seuil.cle}`} className="text-xs">{seuil.libelle}</Label>
                    <ChampDecimal
                      id={`seuil-lcbft-${seuil.cle}`}
                      aria-describedby={note ? `seuil-lcbft-${seuil.cle}-bornes` : undefined}
                      min={seuil.min}
                      max={seuil.max}
                      placeholder={String(seuil.defaut)}
                      value={saisies[seuil.cle] ?? ""}
                      onChange={(v) => setSaisies((prev) => ({ ...prev, [seuil.cle]: v }))}
                      disabled={!modifiable}
                      className="mt-auto h-9"
                    />
                    {note && (
                      <p id={`seuil-lcbft-${seuil.cle}-bornes`} className="typo-erreur-champ">{note}</p>
                    )}
                  </div>
                );
              })}
            </div>
            {modifiable && (
              <BoutonEnregistrer onClick={enregistrer} enCours={enregistrerM.isPending} size="default" />
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
