/**
 * LA RETRAITE ENVISAGÉE DE L'AUTRE MEMBRE DU FOYER, dans l'étiquette Revenus. Une
 * personne = une ligne : son âge de départ et sa pension estimée vivent sur SA
 * fiche (`personne1` de sa ligne), comme son état civil, et s'écrivent par la
 * même route étroite (`useEtatCivilDuMembre`, `PUT .../etat-civil`), jamais dans
 * le `personne2` du porteur. Le bilan imprimé et le bilan retraite les lisent là.
 */
import { Button } from "@/components/ui/button";
import { IndicateurEnregistrement } from "@/components/commun/IndicateurEnregistrement";
import { LigneRetraite } from "@/components/crm/BlocRetraite";
import { useEtatCivilDuMembre } from "@/components/crm/foyer/EtatCivilMembre";

export function RetraiteMembre({ personneId, libelle }: { personneId: string; libelle: string }) {
  const { ficheQ, personne, etat, modifier } = useEtatCivilDuMembre(personneId);

  if (ficheQ.isError && !personne) {
    return (
      <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
        <span>La retraite de {libelle} n'a pas pu être chargée.</span>
        <Button size="sm" variant="outline" className="h-7 text-xs" onClick={() => void ficheQ.refetch()}>
          Réessayer
        </Button>
      </div>
    );
  }
  if (!personne) return null;

  return (
    <LigneRetraite
      libelle={libelle}
      ageDepart={personne.ageDepartRetraite ?? ""}
      pension={personne.pensionRetraiteEstimee ?? ""}
      surModifier={modifier}
      enregistrement={etat === "repos" ? null : <IndicateurEnregistrement etat={etat} />}
    />
  );
}
