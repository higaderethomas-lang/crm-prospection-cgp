/**
 * LES OBJECTIFS DE L'ENTREPRISE ET LA LECTURE DU DIRIGEANT, arrivés de
 * « Patrimoine professionnel » avec le bilan société.
 *
 * Ces clés restent à la racine du bilan du dirigeant : un dirigeant, une
 * lecture, un jeu d'objectifs, quel que soit le nombre de ses sociétés. Chaque
 * fiche société les montre donc à l'identique.
 *
 * Champs vierges, sans texte grisé ; le CGP les remplit librement selon sa
 * découverte.
 *
 * PLUS DE TABLEAU D'OBJECTIFS ICI, même règle que sur le Patrimoine professionnel :
 * pas d'objectifs de l'entreprise séparés. L'onglet en a déjà un, « Objectifs
 * de l'opération ». Les lignes déjà saisies (`objectifsEntreprise`) restent
 * stockées et se lisent ici, sans saisie. La carte garde les projets du
 * dirigeant et son commentaire, d'où son titre.
 */
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import type { LigneObjectif } from "@/lib/objectifs";

import { Champ } from "./champs";

export type AuditGroupe = {
  lectureSituation: string;
  questionOuverteDirigeant: string;
  objectifsEntreprise: LigneObjectif[];
  objectifsEntrepriseCommentaire: string;
  fluxIntersocietes: string;
};

export function ObjectifsEntreprise({ valeurs, poser }: {
  valeurs: AuditGroupe;
  poser: <K extends keyof AuditGroupe>(cle: K, valeur: AuditGroupe[K]) => void;
}) {
  const anciens = valeurs.objectifsEntreprise
    .map((l) => [l.libelle, l.horizon].filter((v) => (v ?? "").trim() !== "").join(", "))
    .filter((ligne) => ligne !== "");
  return (
    <>
      <Card className="marque-card">
        <CardHeader className="pb-2">
          <CardTitle className="typo-card-title">Projets de l'entreprise</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <Champ label="Projets à 3-5 ans (verbatim)">
            <Textarea
              value={valeurs.questionOuverteDirigeant} rows={3} className="text-sm"
              onChange={(e) => poser("questionOuverteDirigeant", e.target.value)}
            />
          </Champ>
          {anciens.length > 0 && (
            <div className="space-y-1.5" data-testid="anciens-objectifs-entreprise">
              <p className="text-xs font-medium text-muted-foreground">Objectifs saisis avant, en lecture : à reprendre dans Objectifs de l'opération au besoin</p>
              <ul className="space-y-1 text-sm">
                {anciens.map((ligne, rang) => <li key={rang}>{ligne}</li>)}
              </ul>
            </div>
          )}
          <Champ label="Commentaire libre">
            <Textarea
              value={valeurs.objectifsEntrepriseCommentaire} rows={3} className="text-sm"
              onChange={(e) => poser("objectifsEntrepriseCommentaire", e.target.value)}
            />
          </Champ>
        </CardContent>
      </Card>
      <Card className="marque-card">
        <CardHeader className="pb-2">
          <CardTitle className="typo-card-title">Lecture de la situation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <Textarea
            aria-label="Lecture de la situation"
            value={valeurs.lectureSituation} rows={4} className="text-sm"
            onChange={(e) => poser("lectureSituation", e.target.value)}
          />
          <Champ label="Commentaires sur les flux entre sociétés">
            <Textarea
              value={valeurs.fluxIntersocietes} rows={3} className="text-sm"
              onChange={(e) => poser("fluxIntersocietes", e.target.value)}
            />
          </Champ>
        </CardContent>
      </Card>
    </>
  );
}
