/**
 * LE DÉTAIL DES EXERCICES, SAISI SUR LA FICHE SOCIÉTÉ.
 *
 * L'audit du dirigeant ne montre que quelques cases sur le dernier exercice
 * clos (chiffre d'affaires, résultat courant avant impôts, impôt sur les
 * sociétés) ; le détail se saisit ici.
 *
 * CE QUE LE TABLEAU REND : les NEUF lignes du bloc CHIFFRES de l'audit du
 * dirigeant et de la fiche société (le même tableau, aux mêmes libellés)
 * sur leurs QUATRE colonnes d'exercice (N-3, N-2, N-1, En cours (prév.)).
 * Trente-six cases, dont la plupart n'ont pas d'autre surface de saisie.
 *
 * IL ÉCRIT LA FICHE DU DIRIGEANT, pas celle de la société : les exercices
 * vivent dans `societes[].exercices[]` de l'audit, et en garder une
 * copie sur la morale ferait deux vérités qui divergeraient à la première
 * correction. L'écran s'en charge (`pages/FicheSociete`), avec le verrou
 * optimiste de CETTE fiche-là.
 *
 * D'OÙ LE BANDEAU DE CONFLIT. La fiche du dirigeant peut être ouverte en
 * même temps sur son propre écran : le serveur refuse alors l'écriture
 * (409 `fiche_perimee`) plutôt que d'écraser. Ce refus se DIT, en
 * français, et « Recharger » NE PERD RIEN : les cases tapées restent, les
 * autres reprennent la version enregistrée (`rebaserExercices`). Ce qui
 * suit le rechargement, `ecrases`, nomme les cases où le serveur portait
 * autre chose que ce qu'on a gardé : le seul vrai conflit, montré plutôt
 * que découvert au prochain rendez-vous.
 */
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import ChampMontant from "@/components/commun/ChampMontant";
import { euros, montantEnNombre } from "@/lib/formats";
import {
  LIGNES_EXERCICE, RANGS_EXERCICE, type EcartExercice, type ExerciceSociete,
} from "@/lib/exercices-societe";

export type ProprietesExercices = {
  /** Les quatre colonnes, toujours complètes (`exercicesDe`). */
  valeurs: ExerciceSociete[];
  poser: (rang: number, cle: keyof ExerciceSociete, valeur: string) => void;
  /** Le serveur a refusé la dernière écriture (verrou optimiste). */
  conflit: boolean;
  recharger: () => void;
  /** Ce que la dernière relecture portait de différent sur les cases qu'on
   *  avait tapées, et que la reprise a gardées telles quelles. */
  ecrases: EcartExercice[];
};

export function ExercicesSociete({
  valeurs, poser, conflit, recharger, ecrases,
}: ProprietesExercices) {
  return (
    <Card className="marque-card">
      <CardHeader className="pb-2">
        <CardTitle className="typo-card-title flex items-center gap-2">
          Exercices
          {/* Le badge dit où ça se range, pas d'où ça vient : le tableau
              n'est plus « repris de l'audit », il partage sa donnée avec
              lui. Le conseiller doit savoir qu'en corrigeant ici il corrige
              l'audit du dirigeant. */}
          <Badge variant="secondary" className="text-xs">
            Partagé avec l'audit du dirigeant
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {conflit && (
          <div
            role="alert"
            className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 space-y-2"
          >
            <p className="text-xs leading-relaxed">
              Fiche modifiée ailleurs. Rechargez : vos saisies restent.
            </p>
            <Button
              size="sm"
              variant="outline"
              className="h-7 text-xs"
              onClick={recharger}
            >
              Recharger les exercices
            </Button>
          </div>
        )}
        {/* CE QUE LA RELECTURE PORTAIT D'AUTRE, sur les cases qu'on avait
            tapées : la saisie a gagné, et le conseiller doit savoir sur quoi.
            Une note, pas une alerte : il n'y a rien à réparer, seulement à
            vérifier. */}
        {ecrases.length > 0 && (
          <p className="text-xs text-muted-foreground leading-relaxed">
            Remplacé :{" "}
            {ecrases.map(({ libelle, rang, valeurServeur }) => (
              `${libelle} ${rang} = ${valeurServeur.trim()
                ? euros(montantEnNombre(valeurServeur)) : "vide"}`
            )).join(" · ")}.
          </p>
        )}
        {/* HUIT LIGNES SUR QUATRE COLONNES, l'ordre et les libellés du
            document (qui en imprime neuf : la ligne « Année » n'est pas à
            l'écran, le RANG de l'exercice suffit à le situer, « N-3 », « En cours (prév.) »...). */}
        <div className="overflow-x-auto">
          <table className="w-full table-fixed min-w-[46rem] text-sm">
            {/* Une légende, et des en-têtes qui disent de quoi ils sont
                l'en-tête : sans `scope`, un lecteur d'écran annonce
                trente-six cases sans dire ni la ligne ni l'exercice. */}
            <caption className="sr-only">
              Chiffres de la société, neuf lignes sur quatre exercices
            </caption>
            <thead>
              <tr className="text-xs font-medium text-muted-foreground">
                <th scope="col" className="w-56 pb-2 text-left">Exercice</th>
                {RANGS_EXERCICE.map((rang) => (
                  <th scope="col" key={rang} className="pb-2 text-left">{rang}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {LIGNES_EXERCICE.map(({ cle, libelle }) => (
                <tr key={cle}>
                  <th
                    scope="row"
                    className="py-1 pr-2 text-left text-xs font-normal text-muted-foreground"
                  >
                    {libelle}
                  </th>
                  {RANGS_EXERCICE.map((rang, i) => (
                    <td key={rang} className="py-1 pr-2">
                      <ChampMontant
                        aria-label={`${libelle} ${rang}`}
                        value={valeurs[i][cle]}
                        onChange={(montant) => poser(i, cle, montant)}
                        placeholder="€"
                        className="h-8"
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardContent>
    </Card>
  );
}
