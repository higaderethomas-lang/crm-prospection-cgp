/**
 * UNE QUESTION OUI / NON EN DEUX PUCES.
 *
 * « Statuts : objet placement présent ? » et « Pouvoirs statutaires
 * suffisants ? » se répondent par des puces, comme le reste de l'outil, et non
 * dans un champ texte. Mêmes puces que le détenteur (`lib/pastilles`) : un seul
 * état « retenu ».
 *
 * La valeur reste un MOT (« Oui », « Non », « » pour sans réponse) : la
 * lecture des rendez-vous l'écrit ainsi (`analyse_rdv/vocabulaires.py`).
 * Une saisie libre d'avant qui n'est ni l'un ni l'autre se lit sous les
 * puces, intacte tant qu'on n'en choisit pas une. Un second clic sur la puce
 * retenue revient à « sans réponse ».
 */
import { PASTILLE_ETEINTE, PASTILLE_FOCUS, PASTILLE_RETENUE } from "@/lib/pastilles";

const CHOIX = ["Oui", "Non"] as const;

/** « oui », « OUI », « Oui » : la réponse normalisée, ou `null`. */
function reponse(valeur: string): (typeof CHOIX)[number] | null {
  const mot = valeur.trim().toLocaleLowerCase("fr-FR");
  return CHOIX.find((c) => c.toLocaleLowerCase("fr-FR") === mot) ?? null;
}

export function PucesOuiNon({ libelle, valeur, surChange }: {
  libelle: string;
  valeur: string;
  surChange: (valeur: string) => void;
}) {
  const retenue = reponse(valeur);
  const autre = retenue === null && valeur.trim() !== "" ? valeur.trim() : null;
  return (
    <div className="space-y-1.5">
      <span className="block text-xs font-medium leading-none text-muted-foreground">{libelle}</span>
      <div role="group" aria-label={libelle} className="flex h-9 items-center gap-1.5">
        {CHOIX.map((choix) => (
          <button
            key={choix} type="button" aria-pressed={retenue === choix}
            onClick={() => surChange(retenue === choix ? "" : choix)}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${PASTILLE_FOCUS} ${retenue === choix ? PASTILLE_RETENUE : PASTILLE_ETEINTE}`}
          >
            {choix}
          </button>
        ))}
      </div>
      {autre && <p className="text-xs text-muted-foreground">Saisi avant : « {autre} »</p>}
    </div>
  );
}
