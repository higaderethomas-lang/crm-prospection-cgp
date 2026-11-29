/**
 * LA SECTION CRÉDIT DE LA FENÊTRE DU BIEN.
 *
 * Cocher « Crédit en cours » déplie la
 * section Crédit DANS la fenêtre du bien, sans seconde fenêtre par-dessus ;
 * un seul « Enregistrer », celui de la fenêtre du bien. La saisie s'écrit au
 * fil de l'eau, comme les champs du bien (`FenetreActif`).
 *
 * « + Ajouter un prêt » sous le dernier prêt saisit une autre ligne
 * de financement dans la même fenêtre (PTZ de 60 000 € et prêt classique pour
 * le solde). La création d'un crédit depuis Charges reste possible.
 *
 * Ni « Bien rattaché » ni « Détenteur » : le prêt est rattaché au
 * bien en cours et reprend son détenteur (`origine: "bien"`).
 *
 * « + Ajouter un prêt » au style des autres sous-ajouts.
 *
 * Les champs sont ceux de la fenêtre du crédit (`ChampsDuPret` : même
 * composant, même ordre, même grille), libellés comme les champs du
 * bien (`Champ`). Le bas de la fenêtre (la note de l'actif) reste au bloc voisin.
 */
import { useState, type ReactNode } from "react";
import { Trash2 } from "lucide-react";

import { SousAjout } from "@/components/commun/GabaritFenetre";
import {
  ChampsDuPret, type BienDeCredit, type PersonneDeCredit,
} from "@/components/crm/FenetreCredit";
import { Champ } from "@/components/societe/champs";
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { libellesDesCredits, type Credit } from "@/lib/bilan-credits";

export function CreditDuBien({
  nomDuBien, bien, credits, biens, personnes, detteDAvant = false, lien,
  surAjouter, surMaj, surRetirer, surRetirerTout,
}: {
  nomDuBien: string;
  /** Le bien, tel que les crédits le connaissent (libellé généré). */
  bien: BienDeCredit | undefined;
  /** Les prêts immobiliers rattachés au bien, dans l'ordre de saisie. */
  credits: Credit[];
  biens: BienDeCredit[];
  personnes: PersonneDeCredit[];
  /** Un `creditRestant` d'avant sur le bien, sans prêt saisi : la case est cochée. */
  detteDAvant?: boolean;
  /** Le lien vers les prêts dans « Charges ». */
  lien?: ReactNode;
  /** Ajoute un prêt neuf au bien (le premier reprend le `creditRestant` d'avant). */
  surAjouter: () => void;
  surMaj: (id: string, patch: Partial<Credit>) => void;
  surRetirer: (id: string) => void;
  /** Décocher « Crédit en cours » : tous les prêts du bien partent. */
  surRetirerTout: () => void;
}) {
  const [confirmeRetrait, setConfirmeRetrait] = useState(false);
  const [pretARetirer, setPretARetirer] = useState<string | null>(null);
  const enCours = credits.length > 0 || detteDAvant;
  // Deux prêts du même bien se distinguent (« PTZ · T2 Tours »).
  const noms = libellesDesCredits(credits, () => bien);

  return (
    <div className="space-y-4 border-t pt-4" data-testid="credit-du-bien">
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm font-medium">
          <Checkbox
            checked={enCours} aria-label={`Crédit en cours sur ${nomDuBien}`}
            onCheckedChange={(v) => {
              if (v) { if (credits.length === 0) surAjouter(); } else if (enCours) setConfirmeRetrait(true);
            }}
          />
          Crédit en cours
        </label>
        {credits.length > 0 && lien}
      </div>
      {confirmeRetrait && (
        <p role="alert" className="flex flex-wrap items-center gap-2 typo-erreur-champ">
          {credits.length > 1 ? "Retirer les prêts de ce bien ?" : "Retirer le crédit de ce bien ?"}
          <Button type="button" size="sm" variant="outline" className="h-6 text-xs" onClick={() => { surRetirerTout(); setConfirmeRetrait(false); }}>Retirer</Button>
          <Button type="button" size="sm" variant="ghost" className="h-6 text-xs" onClick={() => setConfirmeRetrait(false)}>Garder</Button>
        </p>
      )}
      {/* Une dette d'avant sans prêt saisi : le prêt se saisit, son capital restant dû repris. */}
      {credits.length === 0 && detteDAvant && (
        <div><SousAjout onClick={surAjouter}>Saisir le prêt</SousAjout></div>
      )}
      {credits.map((credit, rang) => (
        <div key={credit.id} className={`space-y-3 ${rang > 0 ? "border-t border-dashed pt-4" : ""}`} data-testid="pret-du-bien">
          {/* Plusieurs prêts : chacun se nomme, et se retire seul. */}
          {credits.length > 1 && (
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-sm font-medium" title={noms[credit.id]}>{noms[credit.id]}</p>
              <Button
                type="button" size="icon" variant="ghost" className="h-8 w-8 shrink-0 text-muted-foreground"
                aria-label={`Supprimer le prêt ${noms[credit.id]}`} title="Supprimer"
                onClick={() => setPretARetirer(credit.id)}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          )}
          <ChampsDuPret
            credit={credit} maj={(patch) => surMaj(credit.id, patch)} biens={biens} personnes={personnes}
            immobilier depuisLeBien Cadre={Champ}
          />
        </div>
      ))}
      {credits.length > 0 && (
        <div><SousAjout onClick={surAjouter}>Ajouter un prêt</SousAjout></div>
      )}
      <AlertDialog open={pretARetirer !== null} onOpenChange={(o) => { if (!o) setPretARetirer(null); }}>
        <AlertDialogContent className="max-w-sm">
          <AlertDialogHeader>
            <AlertDialogTitle>Supprimer ce prêt ?</AlertDialogTitle>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Annuler</AlertDialogCancel>
            <AlertDialogAction onClick={() => { if (pretARetirer) surRetirer(pretARetirer); setPretARetirer(null); }}>
              Supprimer
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
