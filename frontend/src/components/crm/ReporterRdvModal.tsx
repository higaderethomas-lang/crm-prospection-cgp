/**
 * Modale de report d'un rendez-vous : l'étape ne change pas, seul le
 * rendez-vous est déplacé. Extrait de CRM.tsx.
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { CalendarClock, Loader2 } from "lucide-react";
import { dateCourte, heureCourte } from "@/lib/formats";
import { nomComplet } from "@/lib/noms";
import { PreparerMailRdv } from "@/components/crm/PreparerMailRdv";
import { ChoixDateRdv } from "@/components/crm/ChoixDateRdv";
import { SelecteurHeureRdv } from "@/components/crm/SelecteurHeureRdv";
import type { Prospect } from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

export function ReporterRdvModal({ prospect, onClose, onConfirm }: {
  prospect: Prospect | null;
  onClose: () => void;
  onConfirm: (prospectId: string, dateRdv: string, heureRdv: string | null) => Promise<void>;
}) {
  /* LE REFUS SE LIT DANS LA MODALE, pas en `toastErreur` : aucun Toaster
     n'est monte, et le bouton rendrait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const [dateRdv, setDateRdv] = useState("");
  const [heureRdv, setHeureRdv] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => { setDateRdv(""); setHeureRdv(""); }, [prospect?.id]);

  if (!prospect) return null;


  const confirmer = async () => {
    if (!dateRdv) return;
    setSaving(true);
    try {
      await onConfirm(prospect.id, dateRdv, heureRdv || null);
    } catch (e) {
      refus(e, "Erreur lors du report du rendez-vous.");
    } finally {
      setSaving(false);
    }
  };

  return (
    /* Échap et le clic sur l'overlay contournaient le disabled={saving} du
       bouton Annuler : fermer pendant l'envoi laisse le CGP sans retour sur
       une écriture en cours. Même garde sur toutes les modales qui écrivent :
       Perte, NoShow, MoveStep, PlanifierRDV, RDV libre de la fiche et import
       de leads. */
    <Dialog open={!!prospect} onOpenChange={(ouvert) => { if (!ouvert && !saving) onClose(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><CalendarClock className="h-5 w-5 text-accent" />Reporter le rendez-vous</DialogTitle>
          <DialogDescription>
            {nomComplet(prospect.prenom, prospect.nom)}
            {/* L'heure, comme la carte du pipe. */}
            {prospect.date_prochain_rdv && <> - RDV actuel le {dateCourte(prospect.date_prochain_rdv)}
              {prospect.heure_prochain_rdv && ` à ${heureCourte(prospect.heure_prochain_rdv)}`}</>}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label>Nouvelle date</Label>
          {/* La semaine du conseiller s'ouvre avec le sélecteur : reporter,
              c'est chercher un
              trou, et c'est précisément ce que la grille montre. */}
          <ChoixDateRdv
            valeur={dateRdv} onChangerDate={setDateRdv}
            heure={heureRdv} onChangerHeure={setHeureRdv}
            conseiller={prospect ? { id: prospect.conseiller_id, nom: prospect.conseiller_nom } : null}
          />
          <Label className="pt-1 block">Heure (facultatif)</Label>
          <SelecteurHeureRdv value={heureRdv} onChange={setHeureRdv} />
          {/* Mail de confirmation sur la nouvelle date : template de l'étape
              courante. Le bloc lui-même n'envoie
              rien côté serveur (mailto: et copie) ; le report, lui, reprogramme
              le rappel automatique, sans nouvelle confirmation : ce
              bloc manuel est le seul canal de confirmation du report. */}
          <div className="pt-2">
            <PreparerMailRdv
              personneId={prospect.id}
              email={prospect.email}
              prenom={prospect.prenom}
              nom={prospect.nom}
              dateRdv={dateRdv}
              heureRdv={heureRdv || null}
              etape={prospect.etape ?? "r_moins_1"}
            />
          </div>
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={onClose} disabled={saving}>Annuler</Button>
          <Button disabled={!dateRdv || saving} onClick={confirmer} className="gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CalendarClock className="h-4 w-4" />}Reporter
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
