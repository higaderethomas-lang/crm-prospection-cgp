/**
 * Les critères du mot de passe, listés sous le champ où la personne choisit
 * le sien (première connexion : `ChangerMotDePasse` ; lien « mot de passe
 * oublié » : `NouveauMotDePasse` ; changement volontaire : Réglages >
 * Compte). Politique de l'écran : 8 caractères minimum, une minuscule, une
 * majuscule, un chiffre et un symbole de l'ensemble ci-dessous, cochés en
 * direct. Le serveur (`POST /mot-de-passe/changement`) exige au moins
 * 8 caractères et au plus 72 octets UTF-8 ; un refus de sa part s'affiche
 * dans l'alerte de l'écran. `criteresManquants` sert au validateur de
 * `CarteCompte` pour bloquer la soumission avant tout appel réseau.
 *
 * PLAFOND DE 72 OCTETS : au-delà, le serveur refuse le mot de passe. Le
 * critère n'apparaît que franchi : toujours coché, il ne dirait rien à
 * personne.
 */
import { Check, Circle } from "lucide-react";

// Les symboles acceptés, et eux seuls : un accent, une espace ou un
// antislash ne comptent pas (un mot de passe dont c'était le seul symbole
// passerait l'écran pour être refusé ensuite).
const SYMBOLES = "!@#$%^&*()_+-=[]{};':\"|<>?,./`~";

/** Le plafond du serveur, en octets UTF-8 : un accent en compte deux. */
const OCTETS_MAX = 72;
const octets = (v: string) => new TextEncoder().encode(v).length;

/** Les critères mesurables, dans l'ordre affiché. `libelle` s'affiche dans
 *  la liste, `manque` s'écrit dans le message de refus du formulaire.
 *  `seulementFranchi` : la ligne ne s'affiche que non remplie. */
const CRITERES: Array<{
  libelle: string;
  manque: string;
  rempli: (v: string) => boolean;
  seulementFranchi?: boolean;
}> = [
  { libelle: "8 caractères minimum", manque: "8 caractères minimum", rempli: (v) => v.length >= 8 },
  { libelle: "Une minuscule", manque: "une minuscule", rempli: (v) => /[a-z]/.test(v) },
  { libelle: "Une majuscule", manque: "une majuscule", rempli: (v) => /[A-Z]/.test(v) },
  { libelle: "Un chiffre", manque: "un chiffre", rempli: (v) => /[0-9]/.test(v) },
  {
    libelle: `Un symbole (${SYMBOLES})`,
    manque: "un symbole",
    rempli: (v) => [...v].some((c) => SYMBOLES.includes(c)),
  },
  {
    libelle: "72 caractères maximum (un accent compte double)",
    manque: "72 caractères maximum (un accent compte double)",
    rempli: (v) => octets(v) <= OCTETS_MAX,
    seulementFranchi: true,
  },
];

/** Libellés (forme « manque ») des critères non remplis, vide si tout l'est. */
export function criteresManquants(valeur: string): string[] {
  return CRITERES.filter((c) => !c.rempli(valeur)).map((c) => c.manque);
}

export default function CriteresMotDePasse({ valeur }: { valeur: string }) {
  return (
    <ul className="space-y-0.5 text-xs text-muted-foreground" role="list" aria-label="Critères du mot de passe">
      {CRITERES.map((c) => {
        const ok = c.rempli(valeur);
        if (c.seulementFranchi && ok) return null;
        // Le libellé des symboles (33 caractères sans espace) peut déborder
        // en demi-colonne dans Réglages : cette entrée seule s'aligne en
        // haut et autorise la coupure du mot.
        const estSymbole = c.manque === "un symbole";
        return (
          <li
            key={c.libelle}
            data-rempli={ok ? "true" : "false"}
            className={`flex gap-1.5 ${estSymbole ? "items-start" : "items-center"}`}
          >
            {ok
              ? <Check className={`h-3.5 w-3.5 text-[hsl(var(--marque-success))] ${estSymbole ? "mt-0.5" : ""}`} aria-hidden />
              : <Circle className={`h-3.5 w-3.5 ${estSymbole ? "mt-0.5" : ""}`} aria-hidden />}
            <span className={estSymbole ? "break-all" : undefined}>{c.libelle}</span>
            <span className="sr-only">{ok ? "rempli" : "manquant"}</span>
          </li>
        );
      })}
    </ul>
  );
}
