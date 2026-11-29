/**
 * Le cycle Créer/Recomposer/Figer d'un document réglementaire composé
 * depuis la fiche (DER, bilan patrimonial), extrait de `AtelierDER.tsx` et
 * `AtelierBilan.tsx` : les deux ateliers portaient EXACTEMENT la même
 * logique de document (mêmes fonctions, mêmes messages d'erreur, seul le
 * type changeait), donc deux endroits à corriger pour un même défaut.
 *
 * CE QUI RESTE DANS CHAQUE ATELIER : `etat` (union de type propre à
 * chacun), le rendu (le DER n'a ni bloc manquant ni carte de titre, le
 * bilan a les deux), et l'aperçu (clé de cache et champs de réponse
 * différents). Ce hook ne porte que ce qui était identique.
 *
 * `affaireId` : certains documents se rattachent à une AFFAIRE, pas à une
 * personne (une personne peut avoir plusieurs affaires). Omis (DER, bilan),
 * le hook garde un seul document actif par type, cherché par type seul.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { clesCrm } from "@/hooks/useCrm";
import { messageErreur } from "@/lib/erreurs";
import {
  creerDocumentGenere, finaliserDocumentGenere, listerDocumentsGeneres,
  recomposerDocumentGenere, telechargerPdfDocument,
  type DocumentGenere, type TypeDocumentReglementaire,
} from "@/lib/api-reglementaire";

export function useAtelierDocument(
  personneId: string,
  type: TypeDocumentReglementaire,
) {
  const qc = useQueryClient();
  const [enCours, setEnCours] = useState(false);
  /* CE QUE LE HOOK NE PEUT PAS AFFICHER. Un hook ne rend rien : il EXPOSE le refus,
     et l'atelier qui le monte l'écrit là
     où son bouton se trouve. */
  const [refus, setRefus] = useState<string | null>(null);
  const [pdfEnCours, setPdfEnCours] = useState(false);

  const documents = useQuery({
    queryKey: clesCrm.documentsReglementaires(personneId),
    queryFn: () => listerDocumentsGeneres(personneId),
  });
  const doc: DocumentGenere | undefined = documents.data?.elements.find(
    (element) => element.type === type,
  );
  /* FIGÉ : le PDF officiel existe, c'est lui que l'aperçu montre. Un
     brouillon n'a pas encore de PDF ; refusé ou signé, le document figé
     reste celui qu'on relit. */
  const fige = doc !== undefined && doc.statut !== "brouillon";

  /* UN SEUL GESTE, ET LE DOCUMENT EST PRÊT : créer le DER le crée
     directement, sans manipulation de créer puis figer.

     Ces documents sont COMPOSÉS depuis la fiche et le cabinet : rien ne s'y rédige, donc rien ne se relit entre les deux étapes.
     Le brouillon n'est qu'un état de passage : il obligerait à revenir
     cliquer « Figer » sur un texte que personne n'a touché.

     Le brouillon EXISTE toujours en base, et c'est ce qui rend l'enchaînement
     sûr : si le figeage échoue (rendu PDF, Storage), le document est là,
     l'écran le montre en brouillon et le geste reste offert. Rien n'est
     perdu, on reclique. */
  const avancer = async () => {
    setEnCours(true);
    setRefus(null);
    try {
      if (!doc) {
        const cree = await creerDocumentGenere(personneId, type);
        // Composé à la création : il n'a pas besoin d'être recomposé.
        await finaliserDocumentGenere(cree.id);
      } else {
        // Recomposé juste avant d'être figé : un brouillon
        // composé n'engage rien, on le réécrit depuis la fiche du moment
        // avant de le figer, ce qui répare aussi bien un contenu vide
        // qu'un contenu périmé par une saisie faite entre le Créer et le
        // Figer (même geste que le wizard d'enveloppe, `/recomposer`).
        await recomposerDocumentGenere(doc.id);
        await finaliserDocumentGenere(doc.id);
      }
      await qc.invalidateQueries({
        queryKey: clesCrm.documentsReglementaires(personneId),
      });
    } catch (erreur) {
      setRefus(messageErreur(erreur, "Le geste n'a pas abouti."));
    } finally {
      setEnCours(false);
    }
  };

  const telechargerOfficiel = async () => {
    if (!doc) return;
    setPdfEnCours(true);
    try {
      await telechargerPdfDocument(doc.id);
    } catch (erreur) {
      setRefus(messageErreur(erreur, "Le PDF officiel n'a pas pu être téléchargé."));
    } finally {
      setPdfEnCours(false);
    }
  };

  return { doc, fige, enCours, avancer, pdfEnCours, telechargerOfficiel, refus };
}
