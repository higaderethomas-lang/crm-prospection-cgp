/**
 * Les règles pures de l'analyse d'un rendez-vous, hors des composants : le
 * récapitulatif écrit sous le dépôt, l'aiguillage d'un fichier (audio ou
 * transcription) et l'occupation de la section Rendez-vous.
 */
import type { AnalyseRendezVousReponse } from "@/lib/api-types";

/** « Rendez-vous analysé : 3 champs remplis, 1 à confirmer, 2 conflits,
 *  patrimoine : 2 éléments ajoutés. » Le patrimoine ne s'annonce que s'il
 *  bouge, et `patrimoine_ajoute` est un COMPTEUR d'éléments (biens,
 *  placements, crédits), jamais un montant. */
export function recapAnalyse(reponse: AnalyseRendezVousReponse): string {
  const nbChamps = reponse.champs_appliques.length;
  const nbConflits = reponse.conflits.length;
  const parts = [
    `${nbChamps} champ${nbChamps > 1 ? "s" : ""} rempli${nbChamps > 1 ? "s" : ""}`,
    `${reponse.a_confirmer.length} à confirmer`,
    `${nbConflits} conflit${nbConflits > 1 ? "s" : ""}`,
  ];
  const nbPatrimoine = reponse.patrimoine_ajoute;
  if (nbPatrimoine > 0) {
    parts.push(
      `patrimoine : ${nbPatrimoine} élément${nbPatrimoine > 1 ? "s" : ""} ajouté${nbPatrimoine > 1 ? "s" : ""}`,
    );
  }
  return `Rendez-vous analysé : ${parts.join(", ")}.`;
}

/** Un fichier audio part à la transcription, tout autre à l'analyse du texte. */
export function estUnAudio(fichier: File): boolean {
  return fichier.type.startsWith("audio/") || /\.(mp3|m4a|wav|ogg|webm)$/i.test(fichier.name);
}

/** Ce qui occupe une carte de rendez-vous : l'analyse (POST synchrone de 30
 *  à 60 s). Remonté à la section, qui gèle les autres cartes. */
export type OccupationRdv = "analyse";

/** L'occupation de la section Rendez-vous : la carte occupée et par quoi. */
export type OccupationSection = { rdvId: string; type: OccupationRdv } | null;

/** Réducteur de l'occupation : une carte prend l'occupation en démarrant et
 *  ne la libère que si elle lui appartient : la fin d'une analyse ne dégèle
 *  jamais la section quand une AUTRE carte est occupée. */
export function reduireOccupation(
  prev: OccupationSection, rdvId: string, type: OccupationRdv | null,
): OccupationSection {
  if (type) return { rdvId, type };
  return prev && prev.rdvId === rdvId ? null : prev;
}
