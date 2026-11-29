/**
 * Modale de mise en pause d'un prospect : il demande à être rappelé dans
 * trois mois, il n'est pas perdu, le conseiller le relancera.
 *
 * Soeur de PerteModal : même geste, même forme, une seule différence de
 * fond. Ici la date de relance est le champ obligatoire, et il n'y a ni
 * motif ni issue à qualifier - une pause n'est pas un échec.
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Loader2, PauseCircle } from "lucide-react";
import { nomComplet } from "@/lib/noms";
import { isoAujourdhui } from "@/lib/date-locale";
import type { Prospect } from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { ChampDateIso } from "@/components/commun/ChampDate";

export function PauseModal({ prospect, onClose, onConfirm }: {
  prospect: Prospect | null;
  onClose: () => void;
  onConfirm: (prospectId: string, dateRelance: string) => Promise<void>;
}) {
  /* LE REFUS SE LIT DANS LA MODALE : il partait en
     `toastErreur`, et aucun Toaster n'est monte -
     le bouton rendait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const [dateRelance, setDateRelance] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => { setDateRelance(""); }, [prospect?.id]);

  if (!prospect) return null;


  const confirmer = async () => {
    if (!dateRelance) return;
    setSaving(true);
    try {
      await onConfirm(prospect.id, dateRelance);
    } catch (e) {
      refus(e, "Erreur lors de la mise en pause.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={!!prospect} onOpenChange={(ouvert) => { if (!ouvert && !saving) onClose(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <PauseCircle className="h-5 w-5 text-muted-foreground" />
            Mettre {nomComplet(prospect.prenom, prospect.nom)} en pause ?
          </DialogTitle>
          <DialogDescription className="sr-only">
            Sort du pipe, relance à la date choisie.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="date-relance-pause">Date de relance</Label>
          <ChampDateIso
            id="date-relance-pause"
            value={dateRelance}
            /* Le serveur refuse une date passée (409 date_passee) : la date
               passée se signale au champ et retient « Mettre en pause » plutôt
               que de laisser partir un appel voué au refus. */
            min={isoAujourdhui()}
            onChange={(v) => setDateRelance(v)}
          />
          <p className="text-xs text-muted-foreground">
            Obligatoire
          </p>
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={onClose} disabled={saving}>Annuler</Button>
          <Button disabled={!dateRelance || dateRelance < isoAujourdhui() || saving} onClick={confirmer} className="gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <PauseCircle className="h-4 w-4" />}
            Mettre en pause
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
