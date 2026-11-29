/**
 * La liste exhaustive du référentiel de pièces, à cocher par le CGP pour
 * UNE personne (migration 0147) : le conseiller choisit les pièces qu'il
 * demande à son client, et chacune est cochée une fois que le client l'a
 * déposée.
 *
 * ENREGISTRE À CHAQUE COCHE, comme le reste de la fiche (aucun bouton
 * Enregistrer séparé) : la checklist EST déjà l'état vivant du dossier, pas
 * un formulaire à valider. Une coche envoie la liste ENTIÈRE (le PUT est
 * la définition, pas une différence) : deux clics rapprochés se résolvent
 * par le dernier parti, jamais par un ordre d'arrivée réseau.
 *
 * COCHÉ = DEMANDÉ, PAS REÇU. L'encadré vert (reçu) suit `pieces_manquantes`
 * du lien de dépôt (même source que le portail et les relances,
 * `relances_pieces.attendues_manquantes`) : une pièce demandée qui n'y
 * figure plus est arrivée.
 */
import { useState } from "react";
import { ChevronDown, Loader2 } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Collapsible, CollapsibleContent, CollapsibleTrigger,
} from "@/components/ui/collapsible";
import {
  useDefinirPiecesDemandees, useEtatLienDepot, usePiecesDemandees,
} from "@/hooks/useCrm";
import { messageErreur } from "@/lib/erreurs";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

export function PiecesDemandeesSelecteur({ personneId }: { personneId: string }) {
  /* LE REFUS SE LIT ICI : sans lui, le menu reviendrait à sa valeur
     d'avant sans que rien n'explique pourquoi. */
  const { compteRendu, refus } = useCompteRendu();
  const requete = usePiecesDemandees(personneId);
  const requeteEtat = useEtatLienDepot(personneId);
  const definir = useDefinirPiecesDemandees(personneId);
  // Le clic qui vient de partir, pour ne pas griser TOUTE la liste le
  // temps d'un aller-retour : une seule ligne attend, les autres restent
  // cliquables.
  const [enVol, setEnVol] = useState<string | null>(null);
  /* Le reste du référentiel, replié : le conseiller l'ouvre quand il veut
     demander une pièce de plus. */
  const [autresOuvertes, setAutresOuvertes] = useState(false);

  if (requete.isLoading) {
    return (
      <div className="flex items-center gap-2 py-3 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />Chargement…
      </div>
    );
  }
  if (requete.isError || !requete.data) {
    return (
      <p className="py-2 text-sm text-destructive">
        {messageErreur(requete.error, "Erreur lors du chargement du référentiel de pièces.")}
      </p>
    );
  }

  const { pieces, referentiel } = requete.data;
  const manquantes = new Set(
    (requeteEtat.data?.pieces_manquantes ?? []).map((p) => p.type),
  );

  const basculer = async (type: string) => {
    const nouvelles = pieces.includes(type)
      ? pieces.filter((p) => p !== type)
      : [...pieces, type];
    setEnVol(type);
    try {
      await definir.mutateAsync(nouvelles);
    } catch (e) {
      refus(e, "Le choix des pièces n'a pas pu être enregistré.");
    } finally {
      setEnVol(null);
    }
  };

  /* CE QUI EST DEMANDÉ EN HAUT, LE RESTE REPLIÉ : seules les pièces
     sélectionnées s'affichent, un bouton plie ou déplie les autres.

     Le référentiel compte une trentaine de lignes : dépliées d'un bloc,
     elles enterreraient les cinq que le conseiller suit vraiment, et l'état
     du dossier (en attente, reçue) se lirait au milieu de cases vides.
     Rien n'est retiré : les autres sont à un clic. */
  const demandees = referentiel.filter((p) => pieces.includes(p.type));
  const autres = referentiel.filter((p) => !pieces.includes(p.type));

  const ligne = (piece: { type: string; libelle: string }) => {
    const demandee = pieces.includes(piece.type);
    const recue = demandee && !manquantes.has(piece.type);
    return (
      <li
            key={piece.type}
            className="flex items-center gap-2 rounded-md px-1.5 py-1 text-sm hover:bg-muted/40"
          >
            <Checkbox
              id={`piece-${piece.type}`}
              checked={demandee}
              disabled={enVol === piece.type}
              onCheckedChange={() => void basculer(piece.type)}
            />
            <label
              htmlFor={`piece-${piece.type}`}
              className="min-w-0 flex-1 cursor-pointer break-words"
            >
              {piece.libelle}
            </label>
            {/* LE STATUT SE LIT COMME UN STATUT : en attente ou reçue.
                Les deux états de la même colonne sont des badges de même
                gabarit,
                et le regard descend une colonne.

                DEUX ÉTATS, PAS TROIS. Une pièce vérifiée n'existe pas
                encore en base : `PieceDossier` porte le dépôt, pas un
                contrôle du CGP. L'inventer ici afficherait un état que
                rien ne fait avancer. */}
            {demandee && (
              <span
                className={`shrink-0 text-xs ${
                  recue
                    ? "marque-badge marque-badge-success"
                    /* `.marque-badge` nu ne pose QUE la forme (pilule,
                       gabarit) : sans fond, « En attente » serait resté du
                       texte. Le fond neutre vient d'une utility, qui gagne
                       sur `@layer components`. */
                    : "marque-badge bg-muted text-muted-foreground"
                }`}
              >
                {recue ? "Reçue" : "En attente"}
              </span>
            )}
      </li>
    );
  };

  return (
    <div className="space-y-2">
      <CompteRendu valeur={compteRendu} />
      {demandees.length > 0 ? (
        <ul className="space-y-1">{demandees.map(ligne)}</ul>
      ) : (
        <p className="px-1.5 text-sm text-muted-foreground">
          Aucune pièce demandée.
        </p>
      )}
      {autres.length > 0 && (
        <Collapsible open={autresOuvertes} onOpenChange={setAutresOuvertes}>
          <CollapsibleTrigger className="flex w-full items-center gap-1.5 rounded-md px-1.5 py-1 text-xs text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <ChevronDown
              className={`h-3.5 w-3.5 transition-transform ${
                autresOuvertes ? "" : "-rotate-90"
              }`}
              aria-hidden
            />
            {autresOuvertes ? "Masquer les autres pièces" : "Demander d'autres pièces"}
            <span className="text-muted-foreground">({autres.length})</span>
          </CollapsibleTrigger>
          <CollapsibleContent>
            <ul className="space-y-1 pt-1">{autres.map(ligne)}</ul>
          </CollapsibleContent>
        </Collapsible>
      )}
    </div>
  );
}

