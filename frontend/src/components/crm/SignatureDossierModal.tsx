/**
 * Modale de signature d'un dossier en Rsign : le dossier est marqué signé
 * (gagné) et sort du pipe. Il n'y a ni base clients ni affaire dans ce CRM :
 * la personne reste un prospect, retrouvable sous le filtre « Signés » de la
 * liste Prospects, avec son business potentiel et son historique.
 *
 * Soeur de PauseModal : même forme, une date (de signature, jamais dans le
 * futur) et un commentaire facultatif.
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { CheckCircle2, Loader2 } from "lucide-react";
import { nomComplet } from "@/lib/noms";
import { isoAujourdhui } from "@/lib/date-locale";
import type { Prospect } from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { ChampDateIso } from "@/components/commun/ChampDate";

export function SignatureDossierModal({ prospect, onClose, onConfirm }: {
  prospect: Prospect | null;
  onClose: () => void;
  onConfirm: (prospectId: string, dateSignature: string, commentaire: string | null) => Promise<void>;
}) {
  const { compteRendu, refus } = useCompteRendu();
  const [dateSignature, setDateSignature] = useState(isoAujourdhui());
  const [commentaire, setCommentaire] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDateSignature(isoAujourdhui());
    setCommentaire("");
  }, [prospect?.id]);

  if (!prospect) return null;

  const dateValide = !!dateSignature && dateSignature <= isoAujourdhui();
  const confirmer = async () => {
    if (!dateValide) return;
    setSaving(true);
    try {
      await onConfirm(prospect.id, dateSignature, commentaire.trim() || null);
    } catch (e) {
      refus(e, "Erreur lors de la signature du dossier.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={!!prospect} onOpenChange={(ouvert) => { if (!ouvert && !saving) onClose(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <CheckCircle2 className="h-5 w-5 text-[hsl(var(--marque-success-texte))]" />
            Dossier de {nomComplet(prospect.prenom, prospect.nom)} signé ?
          </DialogTitle>
          <DialogDescription>
            Le dossier sort du pipe et se retrouve sous le filtre « Signés » de la liste Prospects.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div className="space-y-2">
            <Label htmlFor="date-signature-dossier">Date de signature</Label>
            {/* Le serveur refuse une date future : elle se signale au champ
                et retient le bouton plutôt que de partir vers un refus. */}
            <ChampDateIso
              id="date-signature-dossier"
              value={dateSignature}
              max={isoAujourdhui()}
              onChange={(v) => setDateSignature(v)}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="commentaire-signature">Commentaire (facultatif)</Label>
            <Textarea
              id="commentaire-signature"
              value={commentaire}
              onChange={(e) => setCommentaire(e.target.value)}
              maxLength={2000}
              rows={3}
              className="text-sm"
            />
          </div>
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={onClose} disabled={saving}>Annuler</Button>
          <Button disabled={!dateValide || saving} onClick={confirmer} className="gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
            Marquer signé
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
