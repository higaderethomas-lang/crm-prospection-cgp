/** Modale d'ajout d'un lead. Extrait de CRM.tsx. */
import { useEffect, useState } from "react";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Loader2, UserPlus } from "lucide-react";
import { nomComplet, nomFamille, prenomAffiche } from "@/lib/noms";
import {
  LIBELLES_ORIGINE,
  type CreerLeadCorps, type OriginePersonne,
  type ReferentielCabinet, type ReferentielConseiller,
} from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useMoi } from "@/hooks/useMoi";
import { cabinetRetenu, cabinetsDeCreation, conseillersDeCreation } from "@/lib/cabinets-de-creation";
import { AvertissementDoublons } from "@/components/crm/AvertissementDoublons";
import { useDoublonsAvantCreation } from "@/hooks/useDoublonsAvantCreation";

const LEAD_FORM_VIDE = { nom: "", prenom: "", telephone: "", email: "", origine: "", conseillerId: "", cabinetId: "" };

export function AjouterLeadModal({
  open, onClose, onCreate, conseillers, cabinets, conseillerParDefaut,
}: {
  open: boolean;
  onClose: () => void;
  onCreate: (corps: CreerLeadCorps) => Promise<void>;
  conseillers: ReferentielConseiller[];
  cabinets: ReferentielCabinet[];
  /** Le conseiller du filtre actif de la liste, s'il y en a un. */
  conseillerParDefaut?: string;
}) {
  const [form, setForm] = useState(LEAD_FORM_VIDE);
  const [saving, setSaving] = useState(false);

  /* Le premier cabinet est PRÉSÉLECTIONNÉ quand il y en a plusieurs, même
     raison qu'à la création d'un prospect : le défaut
     « Automatique » n'envoyait aucun `cabinet_id` et prenait 409
     `cabinet_ambigu` une fois le formulaire rempli. Dépendances primitives,
     jamais le tableau : `CRM.tsx` en passe un neuf à chaque rendu tant que la
     requête n'a pas répondu, et la référence rejouerait l'effet. */
  /* LE REFUS SE LIT DANS LA MODALE : aucun Toaster n'est monté, un
     `toastErreur` laisserait le bouton rendre la main sans un mot. */
  const { compteRendu, refus, effacer } = useCompteRendu();

  const nbCabinets = cabinets.length;
  const premierCabinet = cabinets[0]?.id ?? "";
  /* Le refus du geste précédent tombe avec le formulaire : rouverte vide, la fenêtre affichait encore « Téléphone :
     Ce numéro de téléphone n'est pas valide » à côté d'une saisie neuve. */
  useEffect(() => {
    if (open) {
      setForm({
        ...LEAD_FORM_VIDE,
        cabinetId: nbCabinets > 1 ? premierCabinet : "",
      });
      effacer();
    }
  }, [open, nbCabinets, premierCabinet, effacer]);

  /* LE CONSEILLER CONNECTÉ EST PRÉSÉLECTIONNÉ,
     comme à l'ajout d'un prospect : « Non assigné » par défaut faisait partir
     le lead sans conseiller, visible de tout le cabinet et absent des vues
     « Mes ... ». Même effet, même garde : on ne pose le défaut que sur un
     champ encore vide, jamais sur une saisie. */
  /* SOUS UN FILTRE CONSEILLER, LE CONSEILLER FILTRÉ : sans cela, le
     titulaire qui regarde la liste d'un autre conseiller créait un lead
     à son propre nom, qui disparaissait aussitôt de la vue. */
  const { data: moi } = useMoi();
  const moiId = moi?.id ?? "";
  // Ceux pour qui l'on crée, pas ceux qu'on lit.
  const proposables = conseillersDeCreation(conseillers, cabinets, moiId);
  const moiEstConseiller = proposables.some((c) => c.id === moiId);
  const filtreEstConseiller = !!conseillerParDefaut
    && proposables.some((c) => c.id === conseillerParDefaut);
  const defaut = filtreEstConseiller ? conseillerParDefaut : moiEstConseiller ? moiId : "";
  useEffect(() => {
    if (open && defaut) {
      setForm((f) => (f.conseillerId === "" ? { ...f, conseillerId: defaut } : f));
    }
  }, [open, defaut, nbCabinets]);
  /* LE MENU NE PROPOSE QUE LES CABINETS OÙ L'ON CRÉE POUR CE CONSEILLER :
     ceux que la garde accepte et où il est rattaché ; un seul possible est
     présélectionné. Il couvre aussi le conseiller du filtre : son cabinet
     passe devant. */
  const cabinetsPossibles = cabinetsDeCreation(cabinets, form.conseillerId, moiId, conseillers);
  const cabinetEnvoye = nbCabinets > 1 ? cabinetRetenu(cabinetsPossibles, form.cabinetId) : "";

  const doublons = useDoublonsAvantCreation();
  const { oublier } = doublons;
  useEffect(() => { if (open) oublier(); }, [open, oublier]);

  const set = (k: keyof typeof LEAD_FORM_VIDE, v: string) => {
    setForm(f => ({ ...f, [k]: v }));
    // Le refus portait sur la saisie d'avant : il ne survit pas
    // à sa correction.
    effacer();
    // Une saisie qui change se revérifie : l'avertissement portait sur l'autre.
    if (["nom", "prenom", "telephone", "email", "cabinetId"].includes(k)) oublier();
  };

  const enregistrer = async () => {
    if (!form.nom.trim()) return refus(null, "Le nom est obligatoire.");
    /* Même garde qu'à l'import et qu'au serveur : un lead sans téléphone ni email ne peut pas être contacté. */
    if (!form.telephone.trim() && !form.email.trim()) {
      return refus(null, "Un téléphone ou un email est obligatoire.");
    }
    setSaving(true);
    try {
      const libre = await doublons.peutCreer({
        nom: form.nom.trim(),
        prenom: form.prenom.trim() || null,
        telephone: form.telephone.trim() || null,
        email: form.email.trim() || null,
      }, cabinetEnvoye || undefined);
      if (!libre) return;
      await onCreate({
        nom: form.nom.trim(),
        prenom: form.prenom.trim() || undefined,
        telephone: form.telephone.trim() || undefined,
        email: form.email.trim() || undefined,
        origine: (form.origine || undefined) as OriginePersonne | undefined,
        conseiller_id: form.conseillerId || undefined,
        cabinet_id: cabinetEnvoye || undefined,
      });
      onClose();
    } catch (e) {
      refus(e, "Erreur lors de la création du lead.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-lg" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><UserPlus className="h-5 w-5 text-accent" />Ajouter un lead</DialogTitle>
        </DialogHeader>
        {/* `htmlFor`/`id` : sans eux, les quatre champs n'avaient
            ni identifiant, ni `name`, ni `placeholder`, et leurs `<Label>`
            ne leur étaient liés par rien. Un lecteur d'écran annonçait
            quatre zones de saisie anonymes, et cliquer le libellé ne
            donnait pas le focus. */}
        <div className="grid grid-cols-2 gap-3 py-2">
          <div className="space-y-1.5">
            <Label htmlFor="lead-nom">Nom *</Label>
            {/* La casse se forme à la sortie du champ (« Prénom NOM »). */}
            <Input id="lead-nom" value={form.nom} onChange={(e) => set("nom", e.target.value)} onBlur={(e) => set("nom", nomFamille(e.target.value))} maxLength={80} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="lead-prenom">Prénom</Label>
            <Input id="lead-prenom" value={form.prenom} onChange={(e) => set("prenom", e.target.value)} onBlur={(e) => set("prenom", prenomAffiche(e.target.value))} maxLength={80} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="lead-telephone">Téléphone</Label>
            <Input id="lead-telephone" type="tel" value={form.telephone} onChange={(e) => set("telephone", e.target.value)} maxLength={30} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="lead-email">Email</Label>
            <Input id="lead-email" type="email" value={form.email} onChange={(e) => set("email", e.target.value)} maxLength={255} />
          </div>
          <div className="space-y-1.5">
            <Label>Origine</Label>
            {/* Vide tant que rien n'est choisi, sans texte de remplacement. */}
            <Select value={form.origine} onValueChange={(v) => set("origine", v)}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {Object.entries(LIBELLES_ORIGINE).map(([valeur, libelle]) => (
                  <SelectItem key={valeur} value={valeur}>{libelle}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label>Conseiller</Label>
            <Select value={form.conseillerId || "none"} onValueChange={(v) => set("conseillerId", v === "none" ? "" : v)}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="none">- Non assigné -</SelectItem>
                {proposables.map(c => (
                  <SelectItem key={c.id} value={c.id}>{nomComplet(c.prenom, c.nom)}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {/* Un seul cabinet visible : le serveur tranche seul, le champ
              serait du bruit. A plusieurs (compte admin ou responsable), le
              champ porte TOUJOURS un cabinet, le premier par défaut. Plus
              d'option « Automatique » : elle prenait 409
              cabinet_ambigu dès que le conseiller désigné avait plusieurs
              cabinets, ou qu'aucun n'était désigné. */}
          {cabinets.length > 1 && cabinetsPossibles.length > 0 && (
            <div className="space-y-1.5">
              <Label>Cabinet de rattachement</Label>
              <Select value={cabinetEnvoye} onValueChange={(v) => set("cabinetId", v)}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {cabinetsPossibles.map(c => (
                    <SelectItem key={c.id} value={c.id}>{c.nom}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          )}
        </div>
        <AvertissementDoublons correspondances={doublons.correspondances} />
        <DialogFooter className="flex-col items-stretch gap-2 sm:flex-row sm:items-center">
          <CompteRendu valeur={compteRendu} className="sm:mr-auto" />
          <Button variant="outline" onClick={onClose} disabled={saving}>Annuler</Button>
          <Button onClick={enregistrer} disabled={saving} className="gap-1.5">
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}
            {doublons.averti ? "Ajouter quand même" : "Ajouter"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
