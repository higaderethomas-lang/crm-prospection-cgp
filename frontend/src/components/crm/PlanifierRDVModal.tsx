/**
 * Modale de promotion d'un lead en prospect : date du premier rendez-vous.
 *
 * L'ÉTAPE EST TOUJOURS R-1 : « RDV pris », « Planifier RDV » de la liste et
 * « Passer en prospect » de la fiche passent tous par ici. Le rendez-vous
 * pris au téléphone est la présentation du cabinet, l'étape ne se choisit
 * pas (comme pour « Ajouter un prospect »).
 */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { CalendarCheck, Loader2 } from "lucide-react";
import { TelephoneAvecPays } from "@/components/crm/TelephoneAvecPays";
import { ChoixDateRdv } from "@/components/crm/ChoixDateRdv";
import { SelecteurHeureRdv } from "@/components/crm/SelecteurHeureRdv";
import { PreparerMailRdv } from "@/components/crm/PreparerMailRdv";
import { nomComplet } from "@/lib/noms";
import { LIBELLES_ETAPE, type EtapeOpportunite, type Lead } from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

/** Ce que la modale lit du lead : la liste des leads et la fiche le fournissent. */
export type LeadAPlanifier = Pick<Lead, "id" | "prenom" | "nom" | "telephone" | "email" | "conseiller_id" | "conseiller_nom">;

const ETAPE: EtapeOpportunite = "r_moins_1";

export function PlanifierRDVModal({ lead, onClose, onConfirm }: {
  lead: LeadAPlanifier | null;
  onClose: () => void;
  onConfirm: (
    leadId: string, dateRDV: string, heureRDV: string | null, etape: EtapeOpportunite,
  ) => Promise<void>;
}) {
  /* LE REFUS SE LIT DANS LA MODALE : aucun Toaster n'est monté, un
     `toastErreur` laisserait le bouton rendre la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const [dateRDV, setDateRDV] = useState("");
  const [heureRDV, setHeureRDV] = useState("");
  const [saving, setSaving] = useState(false);
  // Même verrou que MoveStepModal : un mail annonçant le rendez-vous est parti
  // Chez le lead, la promotion en prospect doit être enregistrée - sinon il reste
  // Un lead dans le CRM alors qu'il a reçu une convocation.
  const [mailEnvoye, setMailEnvoye] = useState(false);
  const [abandonDemande, setAbandonDemande] = useState(false);

  useEffect(() => {
    setDateRDV("");
    setHeureRDV("");
    setMailEnvoye(false);
    setAbandonDemande(false);
  }, [lead?.id]);

  if (!lead) return null;


  const confirmer = async () => {
    if (!dateRDV) return;
    setSaving(true);
    try {
      await onConfirm(lead.id, dateRDV, heureRDV || null, ETAPE);
    } catch (e) {
      refus(e, "Erreur lors de la promotion du lead.");
    } finally {
      setSaving(false);
    }
  };

  return (
    /* Échap et le clic sur l'overlay contournaient le disabled={saving} du
       bouton Annuler (même garde que ReporterRdvModal). Ils ne ferment
       pas non plus quand un mail est parti : la promotion doit être enregistrée. */
    <Dialog open={!!lead} onOpenChange={(ouvert) => { if (!ouvert && !saving && !mailEnvoye) onClose(); }}>
      <DialogContent className="sm:max-w-md max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><CalendarCheck className="h-5 w-5 text-accent" />Planifier le RDV</DialogTitle>
          {/* Le séparateur ne précède qu'une coordonnée : sans lui, une
              fiche sans téléphone afficherait « Jean MARTIN - - ». */}
          <DialogDescription>
            {nomComplet(lead.prenom, lead.nom)}
            {lead.telephone ? (
              <> - <TelephoneAvecPays telephone={lead.telephone} /></>
            ) : lead.email ? ` - ${lead.email}` : null}
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {/* La semaine du conseiller s'ouvre avec le sélecteur : jour et
              heure d'un même clic, sur ses trous réels. */}
          <div className="space-y-2">
            <Label>Date du rendez-vous</Label>
            <ChoixDateRdv
              valeur={dateRDV} onChangerDate={setDateRDV}
              heure={heureRDV} onChangerHeure={setHeureRDV}
              conseiller={{ id: lead.conseiller_id, nom: lead.conseiller_nom }}
            />
          </div>
          <div className="space-y-2"><Label>Heure (facultatif)</Label><SelecteurHeureRdv value={heureRDV} onChange={setHeureRDV} /></div>
          <p className="text-sm text-muted-foreground">Étape : {LIBELLES_ETAPE[ETAPE]}</p>
          {/* Mail de confirmation : proposé à
              la planification, aucun envoi serveur (mailto: et copie). */}
          <PreparerMailRdv
            personneId={lead.id}
            email={lead.email}
            prenom={lead.prenom}
            nom={lead.nom}
            dateRdv={dateRDV}
            heureRdv={heureRDV || null}
            etape={ETAPE}
            onEnvoye={() => setMailEnvoye(true)}
          />

          {/* Dit POURQUOI la modale ne se ferme plus : un verrou muet se
              vit comme un bug. */}
          {mailEnvoye && (
            <p className="rounded-md border border-[hsl(var(--marque-warning)/0.4)] bg-[hsl(var(--marque-warning)/0.12)] p-3 text-xs text-[hsl(var(--marque-warning-texte))]">
              Mail envoyé : confirmez la planification.
            </p>
          )}
        </div>
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          {/* Demandé DEUX FOIS quand un mail est parti, jamais supprimé :
              le supprimer ferait un piège le jour où la confirmation est
              refusée par le serveur. */}
          <Button
            variant="outline"
            disabled={saving}
            onClick={() => {
              if (mailEnvoye && !abandonDemande) {
                setAbandonDemande(true);
                return;
              }
              onClose();
            }}
          >
            {mailEnvoye
              ? abandonDemande
                ? "Confirmer l'abandon"
                : "Fermer sans enregistrer"
              : "Annuler"}
          </Button>
          <Button disabled={!dateRDV || saving} onClick={confirmer} className="gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CalendarCheck className="h-4 w-4" />}Confirmer
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
