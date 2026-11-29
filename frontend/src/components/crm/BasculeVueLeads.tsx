/**
 * Bascule de l'onglet Leads : « Mes leads » ou « Pot commun », à la place du
 * filtre par statut. Le pot commun : les leads du cabinet sans conseiller, que chacun peut
 * appeler ; un RDV ou une relance à moins de trois mois les fait entrer dans
 * le portefeuille de l'appelant.
 */
import { cn } from "@/lib/utils";

export type VueLeadsCrm = "mes_leads" | "pot_commun" | "tous";

const SEGMENTS: { valeur: VueLeadsCrm; libelle: string }[] = [
  { valeur: "mes_leads", libelle: "Mes leads" },
  { valeur: "pot_commun", libelle: "Pot commun" },
  { valeur: "tous", libelle: "Tous les leads" },
];

/** `avecTous` : « Tous les leads » pour qui voit plus que son portefeuille
 *  (titulaire, assistante, rôle groupe), sans quoi les leads de l'équipe
 *  sortiraient de l'onglet. */
export function BasculeVueLeads({
  vue,
  onVue,
  avecTous = false,
}: {
  vue: VueLeadsCrm;
  onVue: (vue: VueLeadsCrm) => void;
  avecTous?: boolean;
}) {
  return (
    <div role="group" aria-label="Leads affichés" className="inline-flex items-center rounded-full bg-muted p-1">
      {SEGMENTS.filter((s) => avecTous || s.valeur !== "tous").map((s) => (
        <button
          key={s.valeur}
          type="button"
          aria-pressed={vue === s.valeur}
          onClick={() => onVue(s.valeur)}
          className={cn(
            "px-3 py-1 text-xs font-medium rounded-full transition-colors duration-150",
            vue === s.valeur
              ? "bg-card text-foreground shadow-sm"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {s.libelle}
        </button>
      ))}
    </div>
  );
}
