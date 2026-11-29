import { Card, CardContent } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { Field } from "@/components/commun/ChampsFiche";
import { useModePresentation } from "@/components/commun/ModePresentation";

/**
 * Un commentaire libre du CGP, en pied d'une étiquette du bilan, ou les Notes en
 * tête du Journal. Interne : rien en mode « Présentation client ».
 */
export function CommentaireBloc({ valeur, surMaj, libelle = "Commentaire" }: {
  valeur: string; surMaj: (valeur: string) => void; libelle?: string;
}) {
  const presentation = useModePresentation();
  if (presentation) return null;
  return (
    <Card className="marque-card">
      <CardContent className="pt-6">
        <Field label={libelle}>
          <Textarea value={valeur ?? ""} onChange={(e) => surMaj(e.target.value)} rows={3} className="text-sm" aria-label={libelle} />
        </Field>
      </CardContent>
    </Card>
  );
}
