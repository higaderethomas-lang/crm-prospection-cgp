/**
 * Modale de perte d'un prospect : motif obligatoire, « hors cible »
 * réservé à R-1 et R0. Issue obligatoire (perte définitive ou simple
 * report) et commentaire libre obligatoire.
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Textarea } from "@/components/ui/textarea";
import { Loader2, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { nomComplet } from "@/lib/noms";
import {
  LIBELLES_ISSUE_PERTE, LIBELLES_MOTIF_PERTE,
  type IssuePerte, type MotifPerte, type Prospect,
} from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

export function PerteModal({ prospect, onClose, onConfirm }: {
  prospect: Prospect | null;
  onClose: () => void;
  onConfirm: (
    prospectId: string, motif: MotifPerte, issue: IssuePerte, commentaire: string,
  ) => Promise<void>;
}) {
  /* LE REFUS SE LIT DANS LA MODALE : aucun Toaster n'est monte, un
     `toastErreur` laisserait le bouton rendre la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const [motif, setMotif] = useState<MotifPerte | "">("");
  const [issue, setIssue] = useState<IssuePerte | "">("");
  const [commentaire, setCommentaire] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setMotif(""); setIssue(""); setCommentaire("");
  }, [prospect?.id]);

  if (!prospect) return null;

  // Hors cible seulement jusqu'à la fin de R-1 ou R0, on ne va pas
  // en R1 avec quelqu'un qui n'est pas dans la cible (garde serveur).

  const horsCibleInterdit = prospect.etape !== null && !["r_moins_1", "r0"].includes(prospect.etape);

  // Le serveur refuse un commentaire vide après rognage : le bouton
  // reste bloqué tant que la saisie n'est que des espaces.
  const incomplet = !motif || !issue || !commentaire.trim();

  const confirmer = async () => {
    if (incomplet) return;
    setSaving(true);
    try {
      await onConfirm(prospect.id, motif, issue, commentaire.trim());
    } catch (e) {
      refus(e, "Erreur lors de la perte du prospect.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={!!prospect} onOpenChange={(ouvert) => { if (!ouvert && !saving) onClose(); }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><XCircle className="h-5 w-5 text-destructive" />Marquer {nomComplet(prospect.prenom, prospect.nom)} perdu ?</DialogTitle>
          <DialogDescription className="sr-only">Sort du pipe, retrouvable par la recherche.</DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label>Motif</Label>
          <RadioGroup value={motif} onValueChange={(v) => setMotif(v as MotifPerte)}>
            {(Object.entries(LIBELLES_MOTIF_PERTE) as [MotifPerte, string][]).map(([valeur, libelle]) => {
              const desactive = valeur === "hors_cible" && horsCibleInterdit;
              return (
                <div key={valeur} className="flex items-center gap-2">
                  <RadioGroupItem value={valeur} id={`perte-${valeur}`} disabled={desactive} />
                  <Label htmlFor={`perte-${valeur}`} className={cn("text-sm font-normal", desactive ? "text-muted-foreground cursor-not-allowed" : "cursor-pointer")} title={desactive ? "Hors cible ne s'applique qu'aux étapes R-1 et R0" : undefined}>
                    {libelle}
                  </Label>
                </div>
              );
            })}
          </RadioGroup>
        </div>
        <div className="space-y-2">
          <Label>Issue</Label>
          <RadioGroup value={issue} onValueChange={(v) => setIssue(v as IssuePerte)}>
            {(Object.entries(LIBELLES_ISSUE_PERTE) as [IssuePerte, string][]).map(([valeur, libelle]) => (
              <div key={valeur} className="flex items-center gap-2">
                <RadioGroupItem value={valeur} id={`issue-${valeur}`} />
                <Label htmlFor={`issue-${valeur}`} className="text-sm font-normal cursor-pointer">{libelle}</Label>
              </div>
            ))}
          </RadioGroup>
        </div>
        <div className="space-y-2">
          <Label htmlFor="commentaire-perte">Commentaire</Label>
          <Textarea
            id="commentaire-perte"
            value={commentaire}
            onChange={(e) => setCommentaire(e.target.value)}
            maxLength={2000}
            rows={3}
            placeholder="Précisez la perte : contexte, suite à donner (obligatoire)"
            className="text-sm"
          />
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={onClose} disabled={saving}>Annuler</Button>
          <Button disabled={incomplet || saving} onClick={confirmer} className="bg-destructive text-destructive-foreground hover:bg-destructive/90 gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <XCircle className="h-4 w-4" />}Marquer perdu
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
