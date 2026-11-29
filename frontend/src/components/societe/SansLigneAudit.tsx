/**
 * L'ÉTAT VIDE D'UN BLOC QUI VIT AU BILAN DU DIRIGEANT.
 *
 * Qualification, exercices et objectifs de l'entreprise se rangent sur la
 * ligne de la société au bilan de son dirigeant. Sans cette ligne, il faut
 * un état vide qui dise pourquoi et offre le geste, plutôt qu'une page vide
 * ou une phrase sans bouton.
 *
 * Un seul état, dans la carte du bloc, sous son titre ordinaire :
 * - un dirigeant connu : la phrase, et le bouton qui remet la société à son
 *   bilan (`POST /societes/{id}/ligne-audit`) ;
 * - aucun dirigeant : une ligne, et le lien vers « Parties prenantes », où la
 *   carte « Le dirigeant » dit, une seule fois, le geste à faire sur la fiche
 *   du dirigeant (le même paragraphe ne se répète pas dans Qualification,
 *   Exercices et Projets).
 */
import { Link, useLocation } from "react-router-dom";
import { Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { nomComplet } from "@/lib/noms";

/** Le geste, sur la fiche du dirigeant, qui relie une société sans dirigeant.
 *  Dit UNE fois, dans la carte « Le dirigeant » (`CarteDirigeant`). */
export const CHEMIN_RATTACHER_DIRIGEANT =
  "Pour le rattacher, sur sa fiche (statut professionnel Dirigeant), Patrimoine professionnel : « Ajouter une société », le nom de cette société, puis « Rattacher » avec le rôle Dirigeant (part détenue : 0 s'il n'est pas associé).";

/** L'onglet de la fiche société où vit la carte « Le dirigeant ». */
const ANCRE_PARTIES_PRENANTES = "#societe-beneficiaires";

/** La carte que « Comment le rattacher » amène à l'écran :
 *  changer d'onglet ne suffit pas, la carte pourrait rester sous le pli. Le
 *  lien la nomme dans l'état de navigation, comme « N crédits rattachés »
 *  nomme ses crédits (`creditsAOuvrir`) ; la carte s'amène elle-même. */
export const CARTE_DIRIGEANT = "carte-dirigeant";
export type EtatCarteAAmener = { carteAAmener?: string } | null;

export function SansLigneAudit({
  titre, icone, dirigeant, illisible = false, peutEcrire, enCours, surRemettre,
}: {
  titre: string;
  /** La fiche du dirigeant n'a pas pu se lire : on le dit, sans geste. */
  illisible?: boolean;
  icone?: React.ReactNode;
  dirigeant: { prenom?: string | null; nom?: string } | undefined;
  /** Sans droit d'écriture, la phrase seule : un bouton éteint sans raison
   *  n'apprendrait rien. */
  peutEcrire: boolean;
  enCours: boolean;
  surRemettre: () => void;
}) {
  const nom = dirigeant ? nomComplet(dirigeant.prenom, dirigeant.nom) : "";
  // La provenance (`?retour=`) suit le lien, comme les autres renvois de la fiche.
  const { search } = useLocation();
  return (
    <Card className="marque-card" data-testid="sans-ligne-audit">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          {icone}{titre}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-sm text-muted-foreground leading-relaxed">
          {illisible
            ? "La fiche du dirigeant n'a pas pu être lue, et ces informations s'y enregistrent. Rechargez la page, ou ouvrez la fiche du dirigeant."
            : dirigeant
            ? `Ces informations s'enregistrent au bilan de ${nom}, où cette société ne figure pas encore.`
            : "Aucun dirigeant rattaché : ces informations s'enregistrent au bilan du dirigeant."}
        </p>
        {/* Un lien, pas un bouton : la carte vit dans le `fieldset` de lecture
            seule de l'onglet, qui éteint les boutons, jamais une
            navigation (même parti que `CarteDirigeant`). */}
        {!illisible && !dirigeant && (
          <Link
            to={{ search, hash: ANCRE_PARTIES_PRENANTES }}
            state={{ carteAAmener: CARTE_DIRIGEANT } satisfies EtatCarteAAmener}
            className="inline-block text-sm font-medium text-accent hover:underline"
          >
            Comment le rattacher
          </Link>
        )}
        {dirigeant && peutEcrire && (
          <Button
            type="button" variant="outline" size="sm" className="h-8 gap-1.5 text-xs"
            disabled={enCours} onClick={surRemettre}
          >
            {enCours && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Ajouter aux sociétés de {nom}
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
