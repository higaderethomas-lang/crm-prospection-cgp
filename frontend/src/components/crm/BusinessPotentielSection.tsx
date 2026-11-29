/**
 * Le business potentiel d'une fiche : ce que le conseiller pense vendre,
 * saisi À LA MAIN (domaine, prime unique, prime périodique annualisée, part
 * de produits structurés). Aucune gamme ni allocation : le montant est une
 * estimation que le pipe additionne, colonne par colonne.
 *
 * Une seule modale de saisie pour toute l'application (`ModaleBusinessPotentiel`) :
 * la fiche, la liste Prospects, la carte du kanban et la modale d'étape
 * l'ouvrent toutes, pour que la même ligne se retouche partout pareil.
 */
import { useEffect, useState } from "react";
import {
  Briefcase, Euro, Heart, Home, Loader2, Pencil, Plus, Repeat, Shield, TrendingUp,
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ChampMontantNombre } from "@/components/commun/ChampMontant";
import { CorbeilleConfirmee } from "@/components/commun/CorbeilleConfirmee";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { EtatVide } from "@/components/commun/EtatVide";
import {
  useCreerPotentiels, useModifierPotentiel, usePotentiels, useSupprimerPotentiel,
} from "@/hooks/useCrm";
import { faireEntrerDansLePipe } from "@/lib/api";
import {
  ETAPES_PROSPECT, LIBELLES_DOMAINE, LIBELLES_ETAPE,
  type Domaine, type EtapeOpportunite, type PotentielLigne,
} from "@/lib/api-types";
import { euros, montantCompact } from "@/lib/formats";
import { messageErreur } from "@/lib/erreurs";

/* Les domaines proposés à la saisie, avec leur icône. L'immobilier est
   stocké mais pas proposé. */
const DOMAINES_CONFIG: { value: Domaine; icon: typeof Briefcase }[] = [
  { value: "epargne", icon: TrendingUp },
  { value: "retraite", icon: Briefcase },
  { value: "prevoyance", icon: Shield },
  { value: "sante", icon: Heart },
  { value: "emprunteur", icon: Home },
];

/** La ligne ouverte dans la modale : l'amorce d'une création (`{domaine}`
 *  seul) ou la ligne à modifier. */
export type Editing = Partial<PotentielLigne> & { domaine: Domaine };

export function ModaleBusinessPotentiel({
  clientId, ligne, ouvert, onFermer, onEnregistre,
}: {
  clientId: string;
  ligne?: Editing | null;
  ouvert: boolean;
  onFermer: () => void;
  /** La ligne telle que le serveur l'a enregistrée, créée ou retouchée. */
  onEnregistre?: (ligne: PotentielLigne) => void;
}) {
  const { compteRendu, refus, effacer } = useCompteRendu();
  const [editing, setEditing] = useState<Editing | null>(null);
  const [saving, setSaving] = useState(false);
  /* L'étape d'entrée dans le pipe, quand créer le business fait aussi entrer
     une fiche qui n'y a jamais été (conjoint de foyer, société). */
  const [etapeEntree, setEtapeEntree] = useState<EtapeOpportunite>("r1");
  const creerM = useCreerPotentiels();
  const modifierM = useModifierPotentiel();
  const { data } = usePotentiels(ouvert ? clientId : null);
  const jamaisDansLePipe = !!data && data.statut_opportunite === null;
  const estLead = data?.statut_personne === "lead";
  const etapeEnCours = data?.etape_en_cours ?? null;

  /* Le formulaire naît à l'ouverture, de la ligne qu'on ouvre : une modale
     montée en permanence garderait la saisie précédente d'une fiche à
     l'autre. Clé sur l'identité de la ligne, pas sur l'objet. */
  useEffect(() => {
    if (!ouvert) return;
    setEditing(ligne ? { ...ligne } : { domaine: "epargne" });
    setEtapeEntree("r1");
    effacer();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ouvert, ligne?.id, ligne?.domaine, clientId]);

  const handleSave = async () => {
    if (!editing) return;
    // Les quatre montants partent tels que saisis, quel que soit le domaine :
    // le domaine dit ce qu'on vend, pas comment le client paie.
    const corps = {
      domaine: editing.domaine,
      assureur_pressenti: editing.assureur_pressenti || null,
      produit_pressenti: editing.produit_pressenti || null,
      montant_pu: Number(editing.montant_pu) || 0,
      montant_pp_annualise: Number(editing.montant_pp_annualise) || 0,
      montant_ps: Number(editing.montant_ps) || 0,
      prime_annuelle_ht: Number(editing.prime_annuelle_ht) || 0,
      commentaire: editing.commentaire || null,
    };
    // Un montant négatif se refuse par son nom, avant toute écriture.
    if (
      corps.montant_pu < 0 || corps.montant_pp_annualise < 0
      || corps.montant_ps < 0 || corps.prime_annuelle_ht < 0
    ) {
      refus(null, "Un montant ne peut pas être négatif.");
      return;
    }
    /* Le montant se vérifie AVANT toute écriture : le serveur refuse une
       ligne sans montant (409 `montant_requis`), mais après l'entrée dans le
       pipe, qui serait déjà partie. */
    if (
      corps.montant_pu <= 0 && corps.montant_pp_annualise <= 0
      && corps.montant_ps <= 0 && corps.prime_annuelle_ht <= 0
    ) {
      refus(null, "Un montant de projet est requis.");
      return;
    }
    setSaving(true);
    try {
      if (editing.id) {
        const modifiee = await modifierM.mutateAsync({ id: editing.id, personneId: clientId, corps });
        onEnregistre?.(modifiee);
      } else {
        /* L'entrée dans le pipe d'abord : si elle échoue, rien ne part. Un
           business posé sur une fiche hors pipe serait invisible du kanban. */
        if (jamaisDansLePipe && !estLead) {
          await faireEntrerDansLePipe(clientId, { etape: etapeEntree });
        }
        const creees = await creerM.mutateAsync({ personneId: clientId, corps: { lignes: [corps] } });
        if (creees.elements[0]) onEnregistre?.(creees.elements[0]);
      }
      onFermer();
    } catch (e) {
      refus(e, "Erreur lors de l'enregistrement.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={ouvert} onOpenChange={(o) => !o && onFermer()}>
      <DialogContent className="sm:max-w-lg" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>{editing?.id ? "Modifier" : "Ajouter"} un business potentiel</DialogTitle>
        </DialogHeader>
        <CompteRendu valeur={compteRendu} />
        {editing && (
          <div className="space-y-3">
            {/* L'étape commerciale se voit toujours : elle se CHOISIT quand la
                fiche entre dans le pipe, elle se LIT quand la fiche y est
                déjà. Changer d'étape est un autre geste (Avancer, Reculer). */}
            {!editing.id && data && (
              <div className="rounded-lg border bg-muted/30 p-3 space-y-1.5">
                <Label htmlFor="etape-entree-business" className="text-xs">
                  Étape commerciale
                </Label>
                {jamaisDansLePipe && !estLead ? (
                  <Select value={etapeEntree} onValueChange={(v) => setEtapeEntree(v as EtapeOpportunite)}>
                    <SelectTrigger id="etape-entree-business" aria-label="Étape commerciale" className="h-9 bg-background">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {ETAPES_PROSPECT.filter((e) => e !== "r2").map((e) => (
                        <SelectItem key={e} value={e}>{LIBELLES_ETAPE[e]}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <p className="text-sm" id="etape-entree-business">
                    {etapeEnCours ? LIBELLES_ETAPE[etapeEnCours] : "Hors pipe"}
                  </p>
                )}
              </div>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="domaine-business">Domaine</Label>
              <Select value={editing.domaine} onValueChange={(v) => setEditing({ ...editing, domaine: v as Domaine })}>
                <SelectTrigger id="domaine-business"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {DOMAINES_CONFIG.map((d) => (
                    <SelectItem key={d.value} value={d.value}>{LIBELLES_DOMAINE[d.value]}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            {/* PU, PP et part PS sur tous les domaines. La prime annuelle n'a
                pas de champ : une valeur déjà stockée repart telle quelle. */}
            <div className="grid grid-cols-3 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="bp-pu" className="text-xs flex items-center gap-1"><Euro className="h-3 w-3" />PU (€)</Label>
                <ChampMontantNombre id="bp-pu" value={editing.montant_pu} onChange={(montant) => setEditing({ ...editing, montant_pu: montant })} placeholder="0" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="bp-pp" className="text-xs flex items-center gap-1"><Repeat className="h-3 w-3" />PP/an (€)</Label>
                <ChampMontantNombre id="bp-pp" value={editing.montant_pp_annualise} onChange={(montant) => setEditing({ ...editing, montant_pp_annualise: montant })} placeholder="0" />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="bp-ps" className="text-xs">Part PS (€)</Label>
                <ChampMontantNombre id="bp-ps" value={editing.montant_ps} onChange={(montant) => setEditing({ ...editing, montant_ps: montant })} placeholder="0" />
              </div>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="bp-notes">Notes</Label>
              <Textarea id="bp-notes" value={editing.commentaire || ""} onChange={(e) => setEditing({ ...editing, commentaire: e.target.value })} rows={2} placeholder="Notes commerciales, contexte" />
            </div>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onFermer}>Annuler</Button>
          <Button onClick={handleSave} disabled={saving} className="gap-1.5">
            {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {editing?.id ? "Enregistrer" : "Ajouter"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Les badges de montant d'une ligne, partagés avec la modale d'étape. */
export function MontantsBusiness({ bp }: { bp: Pick<PotentielLigne, "montant_pu" | "montant_pp_annualise" | "montant_ps"> }) {
  return (
    <>
      {bp.montant_pu > 0 && <span className="marque-badge marque-badge-gold text-xs">PU {euros(bp.montant_pu)}</span>}
      {bp.montant_pp_annualise > 0 && <span className="marque-badge marque-badge-info text-xs">PP {euros(bp.montant_pp_annualise)}/an</span>}
      {bp.montant_ps > 0 && <span className="marque-badge marque-badge-warning text-xs">PS {euros(bp.montant_ps)}</span>}
    </>
  );
}

/** La section de la fiche : les lignes de business, leurs totaux, et les
 *  gestes d'ajout, de retouche et de retrait. */
export function BusinessPotentielSection({
  clientId, ecriture = true,
}: {
  clientId: string;
  /** Sans la capacité d'écrire le dossier, la section se consulte. */
  ecriture?: boolean;
}) {
  const { compteRendu, refus } = useCompteRendu();
  const [editing, setEditing] = useState<Editing | null>(null);
  const supprimerM = useSupprimerPotentiel();
  const { data, isLoading, isError, error } = usePotentiels(clientId);
  const lignes = data?.elements ?? [];
  const totaux = data?.totaux;

  const supprimer = async (id: string) => {
    try {
      await supprimerM.mutateAsync({ id, personneId: clientId });
    } catch (e) {
      refus(e, "Erreur lors de la suppression.");
    }
  };

  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="typo-card-title">Business potentiel</CardTitle>
          {ecriture && (
            <Button size="sm" variant="outline" className="gap-1.5" onClick={() => setEditing({ domaine: "epargne" })}>
              <Plus className="h-3.5 w-3.5" />Ajouter
            </Button>
          )}
        </div>
        {totaux && lignes.length > 0 && (
          <p className="text-xs text-muted-foreground tabular-nums">
            PU {montantCompact(totaux.montant_pu)} · PP {montantCompact(totaux.montant_pp_annualise)}/an · PS {montantCompact(totaux.montant_ps)}
          </p>
        )}
      </CardHeader>
      <CardContent className="space-y-2">
        <CompteRendu valeur={compteRendu} />
        {isLoading && (
          <div role="status" className="space-y-2">
            <span className="sr-only">Chargement du business potentiel…</span>
            <Skeleton className="h-14 w-full" />
          </div>
        )}
        {isError && (
          <p className="typo-erreur-champ">{messageErreur(error, "Le business potentiel n'a pas pu être lu.")}</p>
        )}
        {!isLoading && !isError && lignes.length === 0 && (
          <EtatVide texte="Aucun business potentiel pour l'instant." />
        )}
        {lignes.map((bp) => {
          const Icon = DOMAINES_CONFIG.find((d) => d.value === bp.domaine)?.icon ?? Briefcase;
          return (
            <div key={bp.id} className="p-3 rounded-lg border hover:bg-muted/30">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-3 min-w-0 flex-1">
                  <div className="h-9 w-9 rounded-lg bg-accent/10 flex items-center justify-center shrink-0">
                    <Icon className="h-4 w-4 text-accent" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <span className="text-sm font-semibold">{LIBELLES_DOMAINE[bp.domaine]}</span>
                    <div className="flex flex-wrap gap-2 mt-1.5"><MontantsBusiness bp={bp} /></div>
                    {bp.commentaire && <p className="text-xs text-muted-foreground mt-1 line-clamp-2">{bp.commentaire}</p>}
                  </div>
                </div>
                {ecriture && (
                  <div className="flex items-center gap-1 shrink-0">
                    {/* Boutons d'icône NOMMÉS : sans nom accessible, ni un
                        lecteur d'écran ni un test ne savent lequel est lequel. */}
                    <Button variant="ghost" size="sm" className="h-7 px-2" aria-label="Modifier ce business potentiel" onClick={() => setEditing(bp)}>
                      <Pencil className="h-3.5 w-3.5" />
                    </Button>
                    <CorbeilleConfirmee
                      className="h-7 w-7"
                      libelle="Supprimer ce business potentiel"
                      question="Supprimer ce business potentiel ?"
                      disabled={supprimerM.isPending}
                      surConfirmer={() => { void supprimer(bp.id); }}
                    />
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </CardContent>
      <ModaleBusinessPotentiel
        clientId={clientId}
        ligne={editing}
        ouvert={!!editing}
        onFermer={() => setEditing(null)}
      />
    </Card>
  );
}
