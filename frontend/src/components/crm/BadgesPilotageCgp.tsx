/**
 * CE QUI NE CONCERNE QUE LE CGP, à côté du nom du client : l'étape du
 * parcours de vente avec le prochain rendez-vous (la complétude du bilan
 * est dans le seul menu de gauche). Le bilan est rempli et partagé avec
 * le client : ce badge reste discret, jamais sur le bilan.
 *
 * Pas de mode confidentiel : ce qui pourrait être caché s'affiche
 * simplement.
 */
import { useQuery } from "@tanstack/react-query";

import { Note } from "@/components/commun/Note";
import { parcoursDeVente } from "@/lib/api-parcours";
import { TITRES_SECTIONS, type ChampManquant, type Completude, type SectionCompletude } from "@/lib/completude-bilan";
import { dateMoyenne } from "@/lib/formats";

/* Le statut (lead, prospect, client) et l'étape
   (R0, R1, R2) sont deux informations distinctes. Le badge ne dit que l'étape ;
   le statut est dit à côté du nom. Un prospect encore en R-1 le
   lit tel quel. */
const ETAPES: Record<string, string> = { r_moins_1: "R-1", r0: "R0", r1: "R1", r2: "R2", r_sign: "Rsign" };

export function libelleParcours(etape: string | null, statut: string | null): string {
  if (statut === "client") return "Client";
  if (statut === "lead") return "Lead";
  return etape ? (ETAPES[etape] ?? "Hors pipe") : "Hors pipe";
}

/** La complétude en indicateur circulaire de 0 à
 *  100 %, à la place de la pastille « Bilan 84 % ». Même encombrement (28 px) ;
 *  l'arc est en or tant que le bilan n'est pas complet, il passe au vert à
 *  100 %. Le pourcentage est écrit dedans : l'arc seul ne se lit pas à 3 %
 *  près, et le lecteur d'écran lit le libellé du bouton. */
export function IndicateurCirculaire({ pct }: { pct: number }) {
  const valeur = Math.min(100, Math.max(0, Math.round(pct)));
  const rayon = 12;
  const circonference = 2 * Math.PI * rayon;
  const complet = valeur >= 100;
  return (
    <span
      className="relative inline-flex h-7 w-7 items-center justify-center" data-testid="indicateur-circulaire"
      data-complet={complet ? "oui" : "non"} aria-hidden
    >
      <svg viewBox="0 0 28 28" className="absolute inset-0 -rotate-90">
        <circle cx="14" cy="14" r={rayon} fill="none" strokeWidth="3" className="stroke-muted" />
        <circle
          cx="14" cy="14" r={rayon} fill="none" strokeWidth="3" strokeLinecap="round"
          className={`transition-[stroke-dashoffset,stroke] duration-300 ease-out motion-reduce:transition-none ${complet ? "stroke-marque-success" : "stroke-marque-gold"}`}
          strokeDasharray={circonference} strokeDashoffset={circonference * (1 - valeur / 100)}
        />
      </svg>
      {/* « 100 » en 11 px toucherait l'anneau (21 px de jour) : trois chiffres
          passent en 9 px. */}
      <span className={`relative ${complet ? "text-[0.5625rem]" : "text-[0.6875rem]" /* typo-micro : pastille (chiffre dans l'anneau de 28 px) */} font-semibold tracking-tight tabular-nums ${complet ? "text-marque-success-texte" : "text-foreground"}`}>
        {valeur}
      </span>
    </span>
  );
}

/** Un client n'a plus d'étape à franchir, un lead n'en a pas encore */
const sansEtape = (statut: string | null) => statut === "client" || statut === "lead";


/** La lecture du parcours d'une personne : celle du badge, partagée par
 *  l'en-tête du foyer (même clé de cache, un seul appel). */
function useParcoursDeVente(personneId: string) {
  return useQuery({
    queryKey: ["parcours-vente", personneId],
    queryFn: () => parcoursDeVente(personneId),
    staleTime: 60_000,
  });
}

/* Pas de pastille « Bilan 97 » ici. La complétude ne s'affiche que
   dans le menu de gauche (titre « Bilan patrimonial »), dont
   l'indicateur ouvre le même détail. */
export function BadgesPilotageCgp({ personneId }: { personneId: string }) {
  const parcours = useParcoursDeVente(personneId);
  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="badges-cgp">
      {/* Le statut Lead / Prospect / Client est déjà dit à côté du nom : le badge n'ajoute que l'étape et le rendez-vous. */}
      {parcours.data && (!sansEtape(parcours.data.statut) || parcours.data.date_prochain_rdv) && (
        <Note texte="Étape du parcours de prospection (R-1, R0, R1, R2, Rsign) et date du prochain rendez-vous. Visible du conseiller seulement.">
          <span tabIndex={0} className="marque-badge marque-badge-info text-xs" data-testid="badge-parcours">
            {sansEtape(parcours.data.statut) ? "" : libelleParcours(parcours.data.etape, parcours.data.statut)}
            {parcours.data.date_prochain_rdv && `${sansEtape(parcours.data.statut) ? "" : " · "}RDV ${dateMoyenne(parcours.data.date_prochain_rdv)}`}
          </span>
        </Note>
      )}
    </div>
  );
}

/** Le détail de la complétude : le pourcentage de chaque rubrique et les champs
 * indispensables encore vides. Ouvert depuis l'indicateur du menu de gauche
 * (l'en-tête n'en porte pas). Avec `surChoisir`, chaque champ manquant est
 * un lien qui mène à lui (bonne étiquette, champ à l'écran). */
export function DetailCompletude({ completude, surChoisir }: {
  completude: Completude;
  surChoisir?: (manquant: ChampManquant) => void;
}) {
  const sections = Object.keys(TITRES_SECTIONS) as SectionCompletude[];
  return (
    <div className="space-y-3">
      <div className="space-y-1">
        {sections.map((section) => (
          <p key={section} className="flex justify-between text-xs">
            <span className="text-muted-foreground">{TITRES_SECTIONS[section]}</span>
            <span className="tabular-nums">{completude.parSection[section]} %</span>
          </p>
        ))}
      </div>
      {completude.manquants.length > 0 ? (
        <div className="space-y-1 border-t pt-2">
          <p className="text-xs font-medium">Champs indispensables à renseigner</p>
          <ul className="list-disc space-y-0.5 pl-4 text-xs text-muted-foreground">
            {completude.manquants.map((m) => (
              <li key={m.cle}>
                {surChoisir ? (
                  <button
                    type="button" onClick={() => surChoisir(m)}
                    className="text-left text-accent underline-offset-2 hover:underline"
                  >
                    {TITRES_SECTIONS[m.section]} : {m.libelle}
                  </button>
                ) : `${TITRES_SECTIONS[m.section]} : ${m.libelle}`}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="border-t pt-2 text-xs text-muted-foreground">Le bilan est complet : il peut être envoyé.</p>
      )}
    </div>
  );
}
