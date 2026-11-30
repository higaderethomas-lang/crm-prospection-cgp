/**
 * Bandeau des propositions issues des rendez-vous analysés, monté en tête
 * de chaque section du bilan concernée. L'analyse d'un rendez-vous
 * applique d'office ce qui est sûr ; ce qui reste (champ incertain, ou en
 * conflit avec une valeur déjà saisie) attend ici un arbitrage humain.
 *
 * Choix d'UI :
 * - une carte par section, filtrée sur les champs de la section : une
 *   proposition s'arbitre là où le champ se corrige, pas dans un centre
 *   de tri global ; aucune proposition pour la section, aucun rendu ;
 * - actions à un clic : Adopter (conflit), Confirmer (à confirmer),
 *   Écarter ; pas de toast de succès, la ligne disparaît d'elle-même par
 *   l'invalidation et le champ apparaît rempli dans la section dessous ;
 * - citation du transcript en petit texte italique sous la valeur (une
 *   infobulle seule la cacherait au tactile) ;
 * - certitude en pastille ambre quand elle n'est pas « affirmé ».
 */
import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Loader2, Sparkles } from "lucide-react";
import { dateMoyenne } from "@/lib/formats";
import {
  CHAMP_BENEFICIAIRE, libelleChampBilan, sectionDuChampBilan, valeurLisible,
  type SectionBilan,
} from "@/lib/champs-bilan";
import {
  useActionPropositionTranscript, usePropositionsTranscript,
} from "@/hooks/useCrm";
import {
  LIBELLES_CERTITUDE, type ActionPropositionTranscript,
} from "@/lib/api-types";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";

export function BandeauPropositions({ personneId, section, morale = false }: {
  personneId: string;
  section: SectionBilan;
  /** La fiche regardée est-elle une personne MORALE ?
   *  Ses champs ont leur propre table de sections et de libellés : un
   *  `horizonPlacement` existe des deux côtés et ne désigne pas le même
   *  onglet. Le drapeau descend jusqu'aux trois fonctions de
   *  `lib/champs-bilan`, qui consultent alors la table société d'abord. */
  morale?: boolean;
}) {
  /* LE REFUS SE LIT ICI, pas en toast : aucun Toaster n'est monté, le geste
     rendrait la main sans un mot. */
  const { compteRendu, refus } = useCompteRendu();
  const propositionsQ = usePropositionsTranscript(personneId);
  const action = useActionPropositionTranscript(personneId);
  /* Arbitrer écrit le dossier : sans la capacité, le bandeau se
     lit et ses gestes s'éteignent, comme dans la section du bilan où il vit
     (le même `fieldset`). */
  const ecritureDossier = useEcritureDossier();
  const [enCours, setEnCours] = useState<string | null>(null);

  const elements = (propositionsQ.data?.elements ?? []).filter(
    (p) => sectionDuChampBilan(p.champ, morale) === section,
  );
  if (elements.length === 0) return null;

  // Gel des actions pendant une action OU un rechargement : entre l'action
  // et le retour du GET, la ligne est encore affichée et un second clic
  // finirait en 409.
  const actionsGelees = enCours !== null || propositionsQ.isFetching;

  const agir = (propositionId: string, geste: ActionPropositionTranscript) => {
    setEnCours(propositionId);
    action.mutate(
      { propositionId, action: geste },
      {
        onError: (e) => refus(e, "Action impossible sur la proposition."),
        onSettled: () => setEnCours(null),
      },
    );
  };

  return (
    <fieldset disabled={!ecritureDossier} className="min-w-0">
    <Card className="marque-card border-accent/30">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-accent" />Propositions des rendez-vous
          <Badge variant="secondary" className="text-xs">{elements.length}</Badge>
        </CardTitle>
        <CompteRendu valeur={compteRendu} className="pt-1" />
      </CardHeader>
      <CardContent className="space-y-2">
        {elements.map((p) => (
          <div key={p.id} className="rounded-lg bg-muted/30 p-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-sm font-medium">{libelleChampBilan(p.champ, morale)}</span>
                  {/* Le back sert toujours une certitude (défaut suppose) :
                      garde de rendu sûr si elle manquait quand même. */}
                  {p.certitude && p.certitude !== "affirme" && (
                    <span className="marque-badge marque-badge-warning">
                      {LIBELLES_CERTITUDE[p.certitude] ?? p.certitude}
                    </span>
                  )}
                  <span className="text-xs text-muted-foreground">
                    RDV du {dateMoyenne(p.date_rdv)}
                  </span>
                </div>
                <p className="mt-0.5 text-sm">
                  {valeurLisible(p.champ, p.valeur, morale)}
                  {p.statut === "conflit" && p.valeur_actuelle && (
                    <span className="text-xs text-muted-foreground">
                      {" "}(au lieu de « {valeurLisible(p.champ, p.valeur_actuelle, morale)} »)
                    </span>
                  )}
                </p>
                {p.citation && (
                  <p className="mt-0.5 text-xs italic text-muted-foreground" title={p.citation}>
                    « {p.citation} »
                  </p>
                )}
              </div>
              <div className="flex shrink-0 gap-1.5">
                <Button
                  size="sm"
                  className="h-7 text-xs"
                  disabled={actionsGelees}
                  onClick={() => agir(p.id, p.statut === "conflit" ? "adopter" : "confirmer")}
                >
                  {enCours === p.id
                    ? <Loader2 className="h-3 w-3 animate-spin" />
                    : p.statut === "conflit"
                      ? "Adopter"
                      /* UN BÉNÉFICIAIRE EFFECTIF SE CRÉE :
                         rien n'a été écrit dans le bilan, il n'y a donc rien
                         à « confirmer » au sens des autres lignes. Le geste
                         fait naître une personne physique et sa liaison ; le
                         bouton doit le dire, sans quoi le conseiller croit
                         valider une case déjà remplie. */
                      : p.champ === CHAMP_BENEFICIAIRE
                        ? "Créer la fiche"
                        : "Confirmer"}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs"
                  disabled={actionsGelees}
                  onClick={() => agir(p.id, "ecarter")}
                >
                  Écarter
                </Button>
              </div>
            </div>
          </div>
        ))}
      </CardContent>
    </Card>
    </fieldset>
  );
}
