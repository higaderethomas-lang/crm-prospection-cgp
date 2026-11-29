/**
 * Les deux gestes du PDF d'un questionnaire FIGÉ : l'ouvrir, le télécharger.
 *
 * Un contrôle LCB-FT figé se comporte comme le DER ou le bilan patrimonial :
 * on peut l'ouvrir dans un nouvel onglet, ou le télécharger.
 *
 * **Le jumeau de `GestesDocument`, et il ne pouvait pas être lui.** Celui-là
 * travaille sur un `document_genere` et son identifiant ; un questionnaire
 * figé n'en a pas - son PDF se rend À LA DEMANDE depuis la ligne validée
 * (`GET /questionnaires/{id}/pdf` : rendu à la demande, rien n'est
 * stocké). Deux magasins, deux routes, mais la MÊME paire de gestes et le
 * même dessin : icône seule pour ouvrir, icône et mot pour télécharger.
 */
import { useState } from "react";
import { ExternalLink, FileDown, Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  ouvrirPdfQuestionnaire, telechargerPdfQuestionnaire,
} from "@/lib/api-questionnaires-envois";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

export function GestesQuestionnaireFige({ envoiId, titre, sansOnglet = false, enLigne = false }: {
  envoiId: string;
  /** Le nom du questionnaire : infobulles, lecteurs d'écran, et titre de
   *  l'onglet pendant que le PDF se charge. */
  titre: string;
  /** N'offrir QUE le téléchargement : une pièce qu'on joint à un dossier se
   *  descend ; l'onglet reste pour celles qu'on relit à l'écran, comme le
   *  LCB-FT client. */
  sansOnglet?: boolean;
  /** LE DESSIN DES LIGNES DE LA CONFORMITÉ CLIENT :
   *  un seul geste en mot, « Voir », qui ouvre le PDF dans un onglet, et le
   *  téléchargement en icône à côté. Les deux mêmes gestes, plus discrets. */
  enLigne?: boolean;
}) {
  const [enCours, setEnCours] = useState<"ouvrir" | "telecharger" | null>(null);
  /* Les deux gestes n'ont AUCUN effet visible quand ils réussissent (un
     onglet s'ouvre, un fichier se pose) : seul l'échec a besoin de mots, et
     il les a ici plutôt qu'en toast. */
  const { compteRendu, refus, effacer } = useCompteRendu();

  const lancer = async (
    quoi: "ouvrir" | "telecharger",
    action: () => Promise<void>,
    echec: string,
  ) => {
    setEnCours(quoi);
    effacer();
    try {
      await action();
    } catch (e) {
      refus(e, echec);
    } finally {
      setEnCours(null);
    }
  };

  if (enLigne) {
    return (
      <span className="flex shrink-0 flex-col items-end gap-1">
        <span className="flex items-center gap-1.5">
          <Button
            variant="outline" size="sm" className="h-8 w-8 shrink-0 p-0"
            disabled={enCours !== null}
            title={`Télécharger ${titre}`} aria-label={`Télécharger ${titre}`}
            onClick={() =>
              void lancer("telecharger", () => telechargerPdfQuestionnaire(envoiId),
                "Le PDF n'a pas pu être téléchargé.")}
          >
            {enCours === "telecharger"
              ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
              : <FileDown className="h-3.5 w-3.5" />}
          </Button>
          <Button
            variant="link" size="sm" className="h-9 px-1.5 text-[13px]"
            disabled={enCours !== null}
            title={`Voir ${titre} dans un nouvel onglet`} aria-label={`Voir ${titre}`}
            onClick={() =>
              void lancer("ouvrir", () => ouvrirPdfQuestionnaire(envoiId, titre),
                "Le document n'a pas pu être ouvert.")}
          >
            {enCours === "ouvrir" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            Voir
          </Button>
        </span>
        <CompteRendu valeur={compteRendu} className="text-right" />
      </span>
    );
  }

  return (
    <span className="flex shrink-0 flex-col items-end gap-1">
      <span className="flex items-center gap-1.5">
        {!sansOnglet && (
        <Button
          variant="outline"
          size="sm"
          className="h-8 w-8 shrink-0 p-0"
          disabled={enCours !== null}
          title={`Ouvrir ${titre} dans un nouvel onglet`}
          aria-label={`Ouvrir ${titre} dans un nouvel onglet`}
          onClick={() =>
            void lancer("ouvrir", () => ouvrirPdfQuestionnaire(envoiId, titre),
              "Le document n'a pas pu être ouvert.")}
        >
          {enCours === "ouvrir"
            ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
            : <ExternalLink className="h-3.5 w-3.5" />}
        </Button>
        )}
        <Button
          variant="outline"
          size="sm"
          className="h-8 gap-1.5 px-2.5 text-xs"
          disabled={enCours !== null}
          title={`Télécharger ${titre}`}
          aria-label={`Télécharger ${titre}`}
          onClick={() =>
            void lancer("telecharger", () => telechargerPdfQuestionnaire(envoiId),
              "Le PDF n'a pas pu être téléchargé.")}
        >
          {enCours === "telecharger"
            ? <Loader2 className="h-3.5 w-3.5 animate-spin" />
            : <FileDown className="h-3.5 w-3.5" />}
          Télécharger
        </Button>
      </span>
      <CompteRendu valeur={compteRendu} className="text-right" />
    </span>
  );
}
