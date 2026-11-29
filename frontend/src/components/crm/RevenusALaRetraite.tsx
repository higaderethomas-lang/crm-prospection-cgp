/**
 * Sous les pensions estimées, en mensuel : « revenus mensuels actuels du foyer · pensions
 * mensuelles estimées · taux de remplacement · perte de revenus en % », avec
 * la mention « Indicatif » (un calcul de sensibilisation, jamais
 * imprimé). Les revenus du patrimoine continuent à la retraite
 * (`revenusDuFoyerALaRetraite`) : leur ligne ne paraît que s'il y en a, pour
 * que le taux se recoupe avec les lignes au-dessus.
 */
import { euros, pourcentage, pourcentageSigne } from "@/lib/formats";

function Ligne({ libelle, children }: { libelle: string; children: React.ReactNode }) {
  return (
    <p className="flex justify-between gap-3">
      <span className="text-muted-foreground">{libelle}</span>
      <span className="shrink-0 tabular-nums">{children}</span>
    </p>
  );
}

const ParMois = ({ montant }: { montant: number }) => (
  <>{euros(montant)}<span className="text-xs text-muted-foreground">/mois</span></>
);

export function RevenusALaRetraite({
  actuelsMensuels, pensionsMensuelles, patrimoineMensuel, tauxRemplacementPct, ecartPct, manquantes = [],
}: {
  actuelsMensuels: number; pensionsMensuelles: number; patrimoineMensuel: number; mensuel?: number;
  tauxRemplacementPct: number | null; ecartPct: number | null; manquantes?: readonly string[];
}) {
  return (
    <div className="space-y-1 pt-2 text-sm" data-testid="revenus-a-la-retraite">
      <p className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
        Revenus à la retraite <span className="font-normal italic">Indicatif</span>
      </p>
      <Ligne libelle="Revenus mensuels actuels du foyer">
        {actuelsMensuels > 0 ? <ParMois montant={actuelsMensuels} /> : "-"}
      </Ligne>
      <Ligne libelle="Pensions mensuelles estimées">
        {/* Une pension manque, les pourcentages attendent ; la ligne dit laquelle. */}
        {manquantes.map((nom) => (
          <span key={nom} className="mr-2 text-xs text-muted-foreground">pension {nom ? `de ${nom} ` : ""}à saisir</span>
        ))}
        <ParMois montant={pensionsMensuelles} />
      </Ligne>
      {patrimoineMensuel > 0 && (
        <Ligne libelle="Revenus du patrimoine, maintenus"><ParMois montant={patrimoineMensuel} /></Ligne>
      )}
      <Ligne libelle="Taux de remplacement">{tauxRemplacementPct === null ? "-" : pourcentage(tauxRemplacementPct, 0)}</Ligne>
      <Ligne libelle={ecartPct !== null && ecartPct > 0 ? "Hausse de revenus" : "Perte de revenus"}>
        {ecartPct === null ? "-" : pourcentageSigne(ecartPct, 0)}
      </Ligne>
    </div>
  );
}
