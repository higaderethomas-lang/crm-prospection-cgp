/**
 * LA NOTE DU CGP SUR UN ACTIF : un champ d'une
 * seule ligne, tout en bas de la fenêtre de l'actif, pour les infos pratiques
 * (répartition fonds euros / UC, clause bénéficiaire, frais). Il ne s'agrandit
 * qu'en cours de saisie : au focus il prend la hauteur de son texte, au départ
 * du focus il redevient une ligne.
 *
 * Interne : la fenêtre ne le pose pas en « Présentation client », et
 * ni le bilan signé ni les documents imprimés ne lisent la clé `note`.
 */
import { useLayoutEffect, useRef, useState } from "react";

import { Champ } from "@/components/societe/champs";
import { Textarea } from "@/components/ui/textarea";

export function ChampNote({ valeur, surMaj }: { valeur: string; surMaj: (valeur: string) => void }) {
  const zone = useRef<HTMLTextAreaElement>(null);
  const [enSaisie, setEnSaisie] = useState(false);
  useLayoutEffect(() => {
    const el = zone.current;
    if (!el) return;
    el.style.height = "";
    if (enSaisie) el.style.height = `${el.scrollHeight}px`;
  }, [valeur, enSaisie]);
  return (
    <div data-testid="champ-note">
      <Champ label="Note">
        <Textarea
          ref={zone} rows={1} value={valeur} data-en-saisie={enSaisie ? "oui" : "non"}
          onFocus={() => setEnSaisie(true)} onBlur={() => setEnSaisie(false)}
          onChange={(e) => surMaj(e.target.value)}
          className={`min-h-9 resize-none py-2 ${enSaisie ? "" : "h-9 overflow-hidden"}`}
        />
      </Champ>
    </div>
  );
}
