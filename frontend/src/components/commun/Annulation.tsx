/**
 * L'annulation d'une suppression, écrite à la place de ce qui vient de partir.
 *
 * La corbeille d'un bien, d'un placement,
 * d'une société, d'un support ou d'une dette retirait la ligne d'un coup, et
 * l'enregistrement automatique la faisait disparaître deux secondes plus tard,
 * sans retour possible. Une confirmation à chaque corbeille apprendrait à
 * cliquer sans lire ; une annulation de quelques secondes rend la faute
 * réparable sans ralentir le geste juste.
 *
 * Pas de toast : les hôtes de notification sont retirés (voir
 * `CompteRendu`). L'offre s'écrit dans la carte où l'on a cliqué.
 */
import { useCallback, useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useRegionVivanteDiscrete } from "@/components/commun/regionVivante";
import { finirReplis } from "@/lib/mouvement";

export type OffreAnnulation = {
  /** La carte où l'offre s'écrit : une page peut en porter plusieurs. */
  zone: string;
  phrase: string;
  annuler: () => void;
} | null;

/** Huit secondes : le temps de voir la ligne partir et de se raviser. */
const DELAI_ANNULATION_MS = 8000;

export function useAnnulation(delaiMs = DELAI_ANNULATION_MS) {
  const [offre, setOffre] = useState<OffreAnnulation>(null);
  /* LE COMPTE À REBOURS S'ARRÊTE SOUS LA MAIN : au
     bout de huit secondes l'offre se démontait même avec le pointeur dessus
     ou le focus clavier sur « Annuler », et le focus tombait sur la page.
     Survolée ou focalisée, l'offre attend ; relâchée, elle repart pour un
     délai entier. */
  const [suspendue, setSuspendue] = useState(false);
  useEffect(() => {
    if (!offre || suspendue) return;
    const minuterie = setTimeout(() => setOffre(null), delaiMs);
    return () => clearTimeout(minuterie);
  }, [offre, delaiMs, suspendue]);
  const proposer = useCallback(
    (zone: string, phrase: string, annuler: () => void) =>
      setOffre({ zone, phrase, annuler }),
    [],
  );
  const retirer = useCallback(() => {
    setOffre(null);
    setSuspendue(false);
  }, []);
  return { offre, proposer, retirer, suspendre: setSuspendue };
}

export function BandeauAnnulation({ annulation, zone }: {
  annulation: ReturnType<typeof useAnnulation>;
  zone: string;
}) {
  const { offre, retirer, suspendre } = annulation;
  const visible = !!offre && offre.zone === zone;
  /* LA RÉGION EXISTE AVANT L'OFFRE, comme `CompteRendu` : montée avec
     sa phrase, elle n'était pas annoncée. Vide, elle reste en `sr-only`, et
     se masque en tête de pile pour ne décaler aucun bloc (`regionVivante`). */
  const ref = useRef<HTMLDivElement>(null);
  useRegionVivanteDiscrete(ref, !visible);
  return (
    <div
      ref={ref}
      aria-live="polite"
      role={visible ? "status" : undefined}
      className={visible ? "offre-arrive flex items-center gap-3 rounded-lg bg-muted/40 px-3 py-2 text-sm" : "sr-only"}
      onMouseEnter={() => suspendre(true)}
      onMouseLeave={() => suspendre(false)}
      onFocus={() => suspendre(true)}
      onBlur={() => suspendre(false)}
    >
      {visible && (
        <>
          {offre.phrase}
          <Button
            type="button"
            variant="link"
            size="sm"
            className="h-auto p-0"
            onClick={() => {
              finirReplis();
              offre.annuler();
              retirer();
            }}
          >
            Annuler
          </Button>
        </>
      )}
    </div>
  );
}
