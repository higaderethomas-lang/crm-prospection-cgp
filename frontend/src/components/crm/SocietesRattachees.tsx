/**
 * LES SOCIÉTÉS RATTACHÉES À UNE PERSONNE, dans l'étiquette « Patrimoine
 * professionnel », qui y ajoute l'audit de
 * chaque société (`details`). Chaque lien dit le rôle, le pourcentage détenu
 * et le mode de détention (en direct ou via une autre société, ce qui chaîne
 * personne, holding et société opérationnelle).
 *
 * Les lignes restent celles de `donnees.societes` : c'est là que le
 * bilan imprimé et les revenus les lisent. Cette carte en édite
 * le lien ; la création sur place ne demande que la dénomination.
 */
import { useState, type FormEvent, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Building2, Link2, Loader2, Plus } from "lucide-react";

import { DetentionSociete } from "@/components/crm/DetentionSociete";
import { Button } from "@/components/ui/button";
import { EtatVide } from "@/components/commun/EtatVide";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { chercherSocietesRattachables, type SocieteRattachable } from "@/lib/api-base-client";
import type { SocietePro } from "@/pages/FicheClient";

const ROLES_SOCIETE = [
  { cle: "dirigeant", libelle: "Dirigeant" },
  { cle: "associe", libelle: "Associé" },
] as const;

export function SocietesRattachees({
  societes, rangs, nomDirect, cheminFicheDe, creationEnCours, onRemplacer, onCreer, onOuvrir, onRetirer,
  pastille, complement, details, personneId, onRattacher,
}: {
  /** La liste ENTIÈRE : la détention via une société du foyer la lit. */
  societes: SocietePro[];
  /** Les rangs des lignes de cette personne. */
  rangs: number[];
  nomDirect: (societe: SocietePro) => string;
  /** Le chemin du bilan société quand il existe déjà. */
  cheminFicheDe: (societe: SocietePro) => string | null;
  creationEnCours: boolean;
  onRemplacer: (rang: number, societe: SocietePro) => void;
  /** Rend vrai quand la société est créée : la fenêtre se ferme alors. */
  onCreer: (nom: string) => Promise<boolean>;
  onOuvrir: (rang: number) => void;
  onRetirer: (rang: number) => void;
  /** Pour chercher les sociétés déjà dans l'outil et s'y rattacher. */
  personneId?: string;
  onRattacher?: (societeId: string, corps: { role: string; parts: string }) => Promise<boolean>;
  /** À qui est la ligne (Monsieur, Madame, Commun). */
  pastille?: (rang: number, societe: SocietePro) => ReactNode;
  /** Ce que le foyer ajoute au lien : à qui va la rémunération. */
  complement?: (rang: number, societe: SocietePro) => ReactNode;
  /** L'audit de la société, sous son lien (« Patrimoine professionnel »). */
  details?: (rang: number, societe: SocietePro) => ReactNode;
}) {
  const [creation, setCreation] = useState(false);
  const [nom, setNom] = useState("");
  const [cible, setCible] = useState<SocieteRattachable | null>(null);
  const [role, setRole] = useState("");
  const [parts, setParts] = useState("");
  const recherche = nom.trim();
  const existantes = useQuery({
    queryKey: ["personne", personneId, "societes-rattachables", recherche],
    queryFn: () => chercherSocietesRattachables(personneId!, recherche),
    enabled: creation && !!personneId && !!onRattacher && recherche.length >= 2,
  });
  const fermer = () => {
    setCreation(false);
    setNom("");
    setCible(null);
    setRole("");
    setParts("");
  };
  const part = Number(parts.replace(",", ".").replace(/\s|%/g, ""));
  // Un dirigeant peut ne rien détenir (gérant non associé) : 0 % lui suffit.
  const lienComplet = !!role && parts.trim() !== "" && (role === "dirigeant" ? part >= 0 : part > 0) && part <= 100;
  const rattacher = async (e: FormEvent) => {
    e.preventDefault();
    if (!cible || !lienComplet || creationEnCours) return;
    if (await onRattacher?.(cible.id, { role, parts })) fermer();
  };

  const valider = async (e: FormEvent) => {
    e.preventDefault();
    const propre = nom.trim();
    if (!propre || creationEnCours) return;
    if (await onCreer(propre)) fermer();
  };

  return (
    <div className="space-y-3">
      {/* L'état vide commun, qui dit quoi faire. */}
      {rangs.length === 0 && <EtatVide texte="Aucune société rattachée." consigne="Ajoutez celles que la personne détient ou dirige." />}
      {rangs.map((rang) => {
        const societe = societes[rang];
        const nomLigne = societe.nom || `Société ${rang + 1}`;
        const chemin = cheminFicheDe(societe);
        return (
          <div key={societe.id ?? rang} data-ligne className="space-y-3 rounded-md border bg-muted/20 p-3">
            <div className="flex flex-wrap items-center gap-2">
              {/* Le nom d'une société sans bilan se corrige ici ; ensuite il se
                  corrige sur son bilan, qui écrit les deux. */}
              {chemin ? (
                <p className="min-w-0 flex-1 truncate text-sm font-medium">{nomLigne}</p>
              ) : (
                <Input
                  value={societe.nom}
                  aria-label={`Nom de la société ${rang + 1}`} className="h-8 min-w-40 flex-1 font-medium"
                  onChange={(e) => onRemplacer(rang, { ...societe, nom: e.target.value })}
                />
              )}
              {pastille?.(rang, societe)}
              {/* Un lien quand le bilan existe : le `fieldset` de lecture
                  seule éteint les boutons, jamais une navigation. */}
              {chemin ? (
                <Button asChild size="sm" variant="outline" className="h-8 gap-1.5 text-xs">
                  <Link to={chemin}><Building2 className="h-3.5 w-3.5" />Ouvrir le bilan société</Link>
                </Button>
              ) : (
                <Button
                  type="button" size="sm" variant="outline" className="h-8 gap-1.5 text-xs"
                  disabled={creationEnCours} onClick={() => onOuvrir(rang)}
                >
                  <Building2 className="h-3.5 w-3.5" />Ouvrir le bilan société
                </Button>
              )}
              <CorbeilleConfirmee
                libelle={`Retirer ${nomLigne}`} title="Retirer" question="Retirer cette société ?" action="Retirer"
                replier surConfirmer={() => onRetirer(rang)}
              />
            </div>
            <div className={`grid gap-3 ${complement ? "sm:grid-cols-[10rem_minmax(0,1fr)_12rem]" : "sm:grid-cols-[10rem_minmax(0,1fr)]"}`}>
              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">Rôle</Label>
                <Select
                  value={societe.role ?? ""}
                  onValueChange={(v) => onRemplacer(rang, { ...societe, role: v as SocietePro["role"] })}
                >
                  <SelectTrigger className="h-9 text-sm" aria-label={`Rôle dans ${nomLigne}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {ROLES_SOCIETE.map((r) => <SelectItem key={r.cle} value={r.cle}>{r.libelle}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs text-muted-foreground">Détention (mode et pourcentage)</Label>
                <DetentionSociete
                  societes={societes}
                  rang={rang}
                  nomDirect={nomDirect(societe)}
                  onChange={(corrigee) => onRemplacer(rang, corrigee)}
                />
              </div>
              {complement?.(rang, societe)}
            </div>
            {details?.(rang, societe)}
          </div>
        );
      })}
      <Button type="button" size="sm" variant="outline" className="h-8 text-xs" onClick={() => setCreation(true)}>
        <Plus className="mr-1 h-3.5 w-3.5" />Ajouter une société
      </Button>

      <Dialog open={creation} onOpenChange={(ouverte) => { if (!ouverte) fermer(); }}>
        <DialogContent className="sm:max-w-md" aria-describedby={undefined}>
          <DialogHeader>
            <DialogTitle className="[overflow-wrap:anywhere]">
              {cible ? `Rattacher ${cible.nom}` : "Nouvelle société"}
            </DialogTitle>
          </DialogHeader>
          {cible ? (
            <form onSubmit={(e) => void rattacher(e)} className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="rattachement-role">Rôle</Label>
                  <Select value={role} onValueChange={setRole}>
                    <SelectTrigger id="rattachement-role" className="h-9 text-sm">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {ROLES_SOCIETE.map((r) => <SelectItem key={r.cle} value={r.cle}>{r.libelle}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="rattachement-part">Part détenue (%)</Label>
                  <Input
                    id="rattachement-part" value={parts} inputMode="decimal" className="h-9"
                    onChange={(e) => setParts(e.target.value)}
                  />
                </div>
              </div>
              <DialogFooter>
                <Button type="button" variant="ghost" onClick={() => setCible(null)}>Retour</Button>
                <Button type="submit" disabled={!lienComplet || creationEnCours}>
                  {creationEnCours && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Rattacher
                </Button>
              </DialogFooter>
            </form>
          ) : (
          <form onSubmit={(e) => void valider(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="denomination-sociale">Dénomination sociale</Label>
              <Input
                id="denomination-sociale" value={nom} autoFocus
                onChange={(e) => setNom(e.target.value)} className="h-9"
              />
            </div>
            {(existantes.data ?? []).length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs text-muted-foreground">Déjà dans l'outil</p>
                {existantes.data!.map((societe) => (
                  <Button
                    key={societe.id} type="button" variant="outline" size="sm"
                    className="h-8 w-full justify-start gap-1.5 text-xs" disabled={creationEnCours}
                    onClick={() => setCible(societe)}
                  >
                    <Link2 className="h-3.5 w-3.5" />Rattacher {societe.nom}
                  </Button>
                ))}
              </div>
            )}
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={fermer}>Annuler</Button>
              <Button type="submit" disabled={!nom.trim() || creationEnCours}>
                {creationEnCours && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Créer
              </Button>
            </DialogFooter>
          </form>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
