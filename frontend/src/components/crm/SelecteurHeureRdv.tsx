/**
 * Sélecteur d'heure de RDV : deux listes côte à côte (heure 7h-21h,
 * minute par pas de 10), à la place de l'input natif type="time" du
 * navigateur - seul champ de l'écran sans la patte shadcn/ui du reste de
 * l'appli. Contrat identique à l'input qu'il
 * remplace : `value`/`onChange` en "HH:MM", chaîne vide = aucune heure.
 */
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";

const HEURES = Array.from({ length: 15 }, (_, i) => String(i + 7).padStart(2, "0"));
const MINUTES = ["00", "10", "20", "30", "40", "50"];
const HEURE_DEFAUT = HEURES[0];
const MINUTE_DEFAUT = "00";

export function SelecteurHeureRdv({ value, onChange, idHeure }: {
  value: string;
  onChange: (value: string) => void;
  /** Reprend l'id porté par le `htmlFor` du `<Label>` existant des 4
   * modales appelantes : évite de toucher leur balisage au-delà du JSX de
   * ce champ. */
  idHeure?: string;
}) {
  const [heure, minute] = value ? value.split(":") : ["", ""];
  // Une valeur hors grille (heure saisie du temps de l'input natif, ou
  // posée par l'API : « 06:45 ») doit S'AFFICHER, pas rendre une case
  // vide : un item de repli la porte en tête de liste.
  const heures = heure && !HEURES.includes(heure) ? [heure, ...HEURES] : HEURES;
  const minutes =
    minute && !MINUTES.includes(minute) ? [minute, ...MINUTES] : MINUTES;

  return (
    <div className="flex items-center gap-2">
      {/* `value` toujours une chaîne définie (jamais `undefined`) : Radix
          avertit sinon d'un composant qui passerait de non contrôlé à
          contrôlé au premier choix. */}
      <Select
        value={heure}
        onValueChange={(h) => onChange(`${h}:${minute || MINUTE_DEFAUT}`)}
      >
        <SelectTrigger id={idHeure} aria-label="Heure" className="w-[88px]">
          <SelectValue placeholder="--" />
        </SelectTrigger>
        <SelectContent>
          {heures.map((h) => <SelectItem key={h} value={h}>{h} h</SelectItem>)}
        </SelectContent>
      </Select>
      <span className="text-muted-foreground">:</span>
      <Select
        value={minute}
        onValueChange={(m) => onChange(`${heure || HEURE_DEFAUT}:${m}`)}
      >
        <SelectTrigger aria-label="Minute" className="w-[88px]">
          <SelectValue placeholder="--" />
        </SelectTrigger>
        <SelectContent>
          {minutes.map((m) => <SelectItem key={m} value={m}>{m}</SelectItem>)}
        </SelectContent>
      </Select>
      {value && (
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="h-8 w-8 shrink-0"
          aria-label="Effacer l'heure"
          onClick={() => onChange("")}
        >
          <X className="h-4 w-4" />
        </Button>
      )}
    </div>
  );
}
