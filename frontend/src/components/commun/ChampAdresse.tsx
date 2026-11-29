/**
 * LA SAISIE D'ADRESSE AVEC AUTOCOMPLÉTION : dès
 * le numéro et la rue, l'adresse complète est proposée avec code postal et
 * ville. Jamais bloquant : sans suggestion (service indisponible, adresse
 * neuve), la saisie reste libre.
 */
import { useEffect, useRef, useState } from "react";

import { Input } from "@/components/ui/input";
import { suggestionsAdresse, type SuggestionAdresse } from "@/lib/api";

export type AdresseChoisie = { adresse: string; codePostal: string; ville: string };

const DELAI_MS = 300;

export function ChampAdresse({ valeur, surSaisie, surChoix, libelle = "Adresse" }: {
  valeur: string;
  surSaisie: (texte: string) => void;
  surChoix: (adresse: AdresseChoisie) => void;
  libelle?: string;
}) {
  const [propositions, setPropositions] = useState<SuggestionAdresse[]>([]);
  const [ouvert, setOuvert] = useState(false);
  const minuteur = useRef<ReturnType<typeof setTimeout> | null>(null);
  const derniere = useRef(0);
  /* La réponse arrive après le délai et le réseau : le CGP a pu quitter le
     champ entre-temps. La liste ne s'ouvre que si le champ a encore le focus
     (sinon la liste resterait ouverte sur les champs suivants). */
  const aLeFocus = useRef(false);

  useEffect(() => () => { if (minuteur.current) clearTimeout(minuteur.current); }, []);

  const chercher = (texte: string) => {
    if (minuteur.current) clearTimeout(minuteur.current);
    if (texte.trim().length < 3) { setPropositions([]); return; }
    minuteur.current = setTimeout(async () => {
      const rang = ++derniere.current;
      try {
        const reponse = await suggestionsAdresse(texte.trim());
        // Une réponse tardive d'une frappe d'avant ne remplace pas la récente.
        if (rang === derniere.current) { setPropositions(reponse.elements); setOuvert(aLeFocus.current); }
      } catch {
        if (rang === derniere.current) setPropositions([]);
      }
    }, DELAI_MS);
  };

  return (
    <div className="relative">
      <Input
        value={valeur} aria-label={libelle} className="h-9" autoComplete="off"
        onChange={(e) => { surSaisie(e.target.value); chercher(e.target.value); }}
        onFocus={() => { aLeFocus.current = true; if (propositions.length > 0) setOuvert(true); }}
        onBlur={() => { aLeFocus.current = false; setTimeout(() => setOuvert(false), 150); }}
        onKeyDown={(e) => { if (e.key === "Escape") setOuvert(false); }}
      />
      {ouvert && propositions.length > 0 && (
        <ul role="listbox" aria-label="Adresses proposées" className="absolute z-20 mt-1 w-full overflow-hidden rounded-md border bg-popover text-sm shadow-md">
          {propositions.map((p) => (
            <li key={p.libelle}>
              <button
                type="button" role="option" aria-selected={false}
                className="block w-full px-3 py-2 text-left hover:bg-muted"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  surChoix({ adresse: p.adresse, codePostal: p.code_postal, ville: p.ville });
                  setPropositions([]); setOuvert(false);
                }}
              >
                {p.libelle}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
