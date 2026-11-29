/**
 * UNE SECTION PAR PERSONNE, UN BLOC PAR MEMBRE : rendez-vous, journal,
 * questionnaires, dossier réglementaire... vivent
 * sur une personne, et l'écran d'un foyer les montre pour chacun, dans
 * l'ordre du foyer, chaque bloc titré du prénom (le titre de carte des
 * sections). Ce qu'on crée dans un bloc part sur SA personne.
 *
 * Une personne seule (un seul membre passé) : l'enfant seul, sans titre,
 * exactement l'écran d'avant.
 *
 * `filtre` choisit les membres MONTRÉS ; c'est le nombre de membres PASSÉS
 * qui décide des titres. Sur un foyer (deux membres passés), un filtre qui
 * n'en garde qu'un rend un seul bloc, toujours titré de son prénom : le
 * bloc d'un foyer dont un seul membre est client dit à qui il est.
 * Un filtre qui n'en garde aucun ne rend rien.
 */
import { Fragment, useId, type ReactNode } from "react";

import { nomFamille, prenomAffiche } from "@/lib/noms";
import type { MembreBilan } from "@/lib/membre-bilan";

export function ParMembre({ membres, filtre, children }: {
  membres: MembreBilan[];
  filtre?: (membre: MembreBilan) => boolean;
  children: (membre: MembreBilan) => ReactNode;
}) {
  const prefixe = useId();
  const montres = filtre ? membres.filter(filtre) : membres;
  if (membres.length < 2) {
    return <>{montres.map((membre) => <Fragment key={membre.personne_id}>{children(membre)}</Fragment>)}</>;
  }
  return (
    <>
      {montres.map((membre) => {
        const prenom = prenomAffiche(membre.prenom) || nomFamille(membre.nom);
        const idTitre = `${prefixe}-${membre.personne_id}`;
        return (
          <section key={membre.personne_id} aria-labelledby={idTitre} className="min-w-0 space-y-4" data-testid="bloc-membre">
            <h2 id={idTitre} className="typo-card-title">{prenom}</h2>
            {children(membre)}
          </section>
        );
      })}
    </>
  );
}
