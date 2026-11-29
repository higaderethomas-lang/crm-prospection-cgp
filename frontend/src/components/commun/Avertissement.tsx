/**
 * Le bandeau d'avertissement : même bordure, même fond, même gouttière
 * partout. Une copie par écran divergerait au premier ajustement de teinte.
 */
import { AlertTriangle } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";

export default function Avertissement({ children }: { children: React.ReactNode }) {
  return (
    <Card className="border-marque-warning/40 bg-marque-warning/10">
      {/* **L'icône est alignée sur la première ligne de texte.** Un `mt-0.5`
          la décalerait de deux pixels vers le bas, ce qui se voit sur un
          bandeau d'une seule ligne. `h-4` vaut exactement la hauteur
          de ligne de `text-xs`, l'alignement est donc juste sans marge. */}
      <CardContent className="flex items-start gap-2 py-3">
        <AlertTriangle className="h-4 w-4 text-[hsl(var(--marque-warning-texte))] shrink-0" />
        <p className="text-xs text-[hsl(var(--marque-warning-texte))]">{children}</p>
      </CardContent>
    </Card>
  );
}
