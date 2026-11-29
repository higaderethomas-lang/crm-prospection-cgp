/**
 * Modale du rendez-vous manqué : motif obligatoire, le prospect
 * reste dans le pipe à son étape.
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { CalendarX, Loader2 } from "lucide-react";
import { dateCourte } from "@/lib/formats";
import { nomComplet } from "@/lib/noms";
import {
  LIBELLES_MOTIF_NON_HONORE, type MotifNonHonore, type Prospect,
} from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

export function NoShowModal({ prospect, onClose, onConfirm }: {
  prospect: Prospect | null;
  onClose: () => void;
  onConfirm: (prospectId: string, motif: MotifNonHonore) => Promise<void>;
}) {
  /* LE REFUS SE LIT DANS LA MODALE : il partait en `toastErreur`, et aucun
     Toaster n'est monté, donc le bouton rendait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const [motif, setMotif] = useState<MotifNonHonore | "">("");
  const [saving, setSaving] = useState(false);

  useEffect(() => { setMotif(""); }, [prospect?.id]);

  if (!prospect) return null;


  const confirmer = async () => {
    if (!motif) return;
    setSaving(true);
    try {
      await onConfirm(prospect.id, motif);
    } catch (e) {
      refus(e, "Erreur lors du marquage du rendez-vous manqué.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={!!prospect} onOpenChange={(ouvert) => { if (!ouvert && !saving) onClose(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><CalendarX className="h-5 w-5 text-destructive" />Rendez-vous manqué</DialogTitle>
          <DialogDescription>
            {nomComplet(prospect.prenom, prospect.nom)}
            {prospect.date_prochain_rdv && <> - RDV du {dateCourte(prospect.date_prochain_rdv)}</>}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label>Motif</Label>
          <RadioGroup value={motif} onValueChange={(v) => setMotif(v as MotifNonHonore)}>
            {(Object.entries(LIBELLES_MOTIF_NON_HONORE) as [MotifNonHonore, string][]).map(([valeur, libelle]) => (
              <div key={valeur} className="flex items-center gap-2">
                <RadioGroupItem value={valeur} id={`no-show-${valeur}`} />
                <Label htmlFor={`no-show-${valeur}`} className="text-sm font-normal cursor-pointer">{libelle}</Label>
              </div>
            ))}
          </RadioGroup>
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={onClose} disabled={saving}>Annuler</Button>
          <Button disabled={!motif || saving} onClick={confirmer} className="bg-destructive text-destructive-foreground hover:bg-destructive/90 gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CalendarX className="h-4 w-4" />}Marquer manqué
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
