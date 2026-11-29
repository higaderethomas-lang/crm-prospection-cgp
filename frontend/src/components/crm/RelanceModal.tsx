/**
 * Modale « À rappeler » : date de relance facultative, le statut
 * n'est écrit qu'à la confirmation. Extrait de CRM.tsx.
 * Préremplie avec la date déjà posée sur le lead, s'il y en a une : sert
 * aussi à reprogrammer une relance depuis la colonne Action.
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { AlarmClock, Loader2 } from "lucide-react";
import { isoAujourdhui } from "@/lib/date-locale";
import { useValeurCourante } from "@/hooks/useValeurCourante";
import { TelephoneAvecPays } from "@/components/crm/TelephoneAvecPays";
import { nomComplet } from "@/lib/noms";
import type { Lead } from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { ChampDateIso } from "@/components/commun/ChampDate";

export function RelanceModal({ lead, onClose, onConfirm }: {
  lead: Lead | null;
  onClose: () => void;
  onConfirm: (leadId: string, dateRelance: string | null) => Promise<void>;
}) {
  /* LE REFUS SE LIT DANS LA MODALE : aucun Toaster n'est monté, un
     `toastErreur` laisserait le bouton rendre la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const [dateRelance, setDateRelance] = useState("");
  const [saving, setSaving] = useState(false);

  // Recopiée quand on change de lead, jamais quand le même est relu pendant
  // la saisie (`useValeurCourante`).
  const leadCourant = useValeurCourante(lead);
  const leadId = lead?.id;
  useEffect(() => {
    setDateRelance(leadCourant.current?.date_relance ?? "");
  }, [leadId, leadCourant]);

  if (!lead) return null;


  const confirmer = async (avecDate: boolean) => {
    /* `min` ne borne que le calendrier : la saisie au clavier passait une
       date passée. Le serveur la refuse
       aussi ; la date déjà posée sur le lead, elle, se garde. */
    if (avecDate && dateRelance < isoAujourdhui() && dateRelance !== lead.date_relance) {
      refus(null, "La date de relance ne peut pas être passée.");
      return;
    }
    setSaving(true);
    try {
      await onConfirm(lead.id, avecDate && dateRelance ? dateRelance : null);
    } catch (e) {
      refus(e, "Erreur lors du changement de statut.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={!!lead} onOpenChange={onClose}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><AlarmClock className="h-5 w-5 text-accent" />À rappeler</DialogTitle>
          <DialogDescription>{nomComplet(lead.prenom, lead.nom)} - <TelephoneAvecPays telephone={lead.telephone} /></DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="date-relance-lead">Date de relance (facultative)</Label>
          <ChampDateIso id="date-relance-lead" min={isoAujourdhui()} value={dateRelance} onChange={(v) => setDateRelance(v)} />
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={onClose} disabled={saving}>Annuler</Button>
          <Button variant="outline" onClick={() => confirmer(false)} disabled={saving}>Sans date</Button>
          {/* « CONFIRMER », PAS « ENREGISTRER » : cette modale
              ne crée rien et n'édite aucun formulaire, elle fait passer un
              lead au statut « à rappeler » - le même genre de geste que
              PlanifierRDVModal et MoveStepModal, qui disent « Confirmer ».
              Le code le disait déjà : la prop s'appelle `onConfirm`. */}
          <Button disabled={!dateRelance || saving} onClick={() => confirmer(true)} className="gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <AlarmClock className="h-4 w-4" />}Confirmer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
