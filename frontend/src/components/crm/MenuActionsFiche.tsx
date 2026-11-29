/**
 * LE MENU « … » DE L'EN-TÊTE DE LA FICHE : les gestes rares et lourds de conséquences,
 * rangés hors de vue. « Séparer le foyer » quitte le voisinage de l'indicateur
 * d'enregistrement ; le conseiller et la suppression quittent la barre
 * affichée entre l'état civil et la situation familiale. Chaque geste garde
 * sa logique et sa confirmation d'avant : seul l'endroit change.
 *
 * Sur l'écran du foyer, la suppression reste nommée par membre (« Supprimer
 * Mireille ») : on ne supprime jamais le foyer entier par erreur. Masqué en
 * « Présentation client », par la fiche.
 *
 * La fiche société suit la même règle, sa
 * suppression passe ici ; sans membre (`membres` vide), pas de « Changer de
 * conseiller » (la fiche société n'en offrait pas).
 */
import { useRef, useState } from "react";
import { MoreHorizontal } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ConfirmationSuppressionFiche } from "@/components/crm/ConfirmationSuppressionFiche";
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { SelecteurConseillerFiche } from "@/components/crm/SelecteurConseillerFiche";
import { SeparerFoyer } from "@/components/crm/foyer/SeparerFoyer";
import { useFichePropre } from "@/components/crm/foyer/EtatCivilMembre";

export type MembreDuMenu = {
  personneId: string;
  /** Le prénom affiché au-dessus de son conseiller sur l'écran du foyer ;
   *  `null` pour une personne seule. */
  prenom: string | null;
  /** Le conseiller déjà lu avec la fiche chargée ; `undefined` : il se lit
   *  sur la ligne propre du membre, comme son état civil. */
  conseillerConnu?: string | null;
};

export type SuppressionDuMenu = {
  personneId: string;
  /** « Supprimer la fiche » seule, « Supprimer Mireille » sur le foyer. */
  libelle: string;
  /** « Prénom NOM » de la SEULE fiche qui part. */
  nom: string;
  /** Une phrase propre au contexte (séparation du foyer). */
  note?: string;
};

function ConseillerDuMembre({ membre }: { membre: MembreDuMenu }) {
  const propre = useFichePropre(membre.personneId, membre.conseillerConnu === undefined);
  const conseillerId = membre.conseillerConnu !== undefined
    ? membre.conseillerConnu
    : propre.data?.personne?.conseiller_id ?? null;
  return (
    <div className="space-y-1">
      {membre.prenom && <p className="text-sm font-medium">{membre.prenom}</p>}
      <SelecteurConseillerFiche personneId={membre.personneId} conseillerId={conseillerId} />
    </div>
  );
}

type Fenetre = { type: "separer" | "conseiller" | "supprimer" } | null;

export function MenuActionsFiche({ membres, separerDepuis, suppressions, surSupprimer }: {
  /** Vide : pas de « Changer de conseiller » (fiche société). */
  membres: MembreDuMenu[];
  /** La personne de l'URL sur l'écran du foyer, si l'on peut écrire ; `null` sinon. */
  separerDepuis: string | null;
  /** Vide sans la capacité d'écrire le dossier. */
  suppressions: SuppressionDuMenu[];
  surSupprimer: (personneId: string) => void | Promise<void>;
}) {
  const [fenetre, setFenetre] = useState<Fenetre>(null);
  /* La dernière suppression choisie reste lue pendant l'animation de sortie :
     la fenêtre ne se vide pas en se fermant. */
  const [suppression, setSuppression] = useState<SuppressionDuMenu | null>(null);
  const fermer = (ouvert: boolean) => { if (!ouvert) setFenetre(null); };
  /* L'item du menu qui a ouvert la fenêtre n'existe plus à sa fermeture :
     le focus revient au bouton « … », pas au `body`. */
  const declencheur = useRef<HTMLButtonElement>(null);
  const rendreLeFocus = (evenement: Event) => {
    evenement.preventDefault();
    declencheur.current?.focus({ preventScroll: true });
  };
  return (
    <>
      {/* Non modal : le menu se referme pendant que la confirmation s'ouvre,
          sans laisser la page sourde aux clics une fois celle-ci fermée. */}
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <Button ref={declencheur} variant="ghost" size="sm" className="h-8 w-8 p-0" aria-label="Autres actions" title="Autres actions">
            <MoreHorizontal className="h-4 w-4" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          {separerDepuis && (
            <DropdownMenuItem onSelect={() => setFenetre({ type: "separer" })}>Séparer le foyer</DropdownMenuItem>
          )}
          {membres.length > 0 && (
            <DropdownMenuItem onSelect={() => setFenetre({ type: "conseiller" })}>Changer de conseiller</DropdownMenuItem>
          )}
          {suppressions.length > 0 && (separerDepuis || membres.length > 0) && <DropdownMenuSeparator />}
          {suppressions.map((choix) => (
            <DropdownMenuItem
              key={choix.personneId}
              className="text-destructive focus:text-destructive"
              onSelect={() => { setSuppression(choix); setFenetre({ type: "supprimer" }); }}
            >
              {choix.libelle}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>

      {separerDepuis && (
        <SeparerFoyer personneId={separerDepuis} ouvert={fenetre?.type === "separer"} surOuvert={fermer} surFermetureFocus={rendreLeFocus} />
      )}

      <Dialog open={fenetre?.type === "conseiller"} onOpenChange={fermer}>
        <DialogContent className="sm:max-w-md" onCloseAutoFocus={rendreLeFocus}>
          <DialogHeader>
            <DialogTitle>Conseiller</DialogTitle>
            <DialogDescription>Le changement se confirme avant de s'appliquer.</DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            {membres.map((membre) => <ConseillerDuMembre key={membre.personneId} membre={membre} />)}
          </div>
        </DialogContent>
      </Dialog>

      {suppression && (
        <ConfirmationSuppressionFiche
          personneId={suppression.personneId}
          nom={suppression.nom}
          note={suppression.note}
          ouvert={fenetre?.type === "supprimer"}
          surOuvert={fermer}
          surFermetureFocus={rendreLeFocus}
          surConfirmer={() => surSupprimer(suppression.personneId)}
        />
      )}
    </>
  );
}
