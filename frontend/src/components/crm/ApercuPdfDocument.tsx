/**
 * Le PDF d'un document réglementaire, affiché DANS LA PAGE.
 *
 * Né dans le wizard d'enveloppe, partagé ici quand l'atelier du bilan a eu
 * besoin du même montage : un simple aperçu du document déjà figé, dans le
 * même esprit que l'affichage d'un document signé juste en dessous. Deux copies
 * auraient divergé au premier ajustement.
 *
 * La route du PDF est authentifiée : jamais un simple `src`, le blob se
 * récupère avec le jeton (`urlBlobPdfDocument`).
 *
 * LE BLOB EST EN CACHE react-query : à l'étape Prévisualisation du wizard,
 * cliquer d'un document à l'autre re-téléchargeait le PDF à chaque passage.
 * `staleTime: Infinity` par `documentId` : un document dont l'aperçu existe est
 * figé (un finalisé ne se recompose jamais), et une nouvelle version est un
 * NOUVEAU document, donc une autre clé. L'object URL se révoque quand le
 * cache lâche l'entrée (événement `removed`), plus au démontage : c'est le
 * cache qui possède l'URL désormais, pas le composant.
 */
import { useEffect } from "react";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";

import { urlBlobPdfDocument } from "@/lib/api-enveloppes";
import { revoquerUrlObjet as revoquer } from "@/lib/pose-fichier";

export const CLE_APERCU_PDF = "apercu-pdf-document";

/* UN ABONNEMENT PAR CLIENT, posé une fois : quand le cache retire une
   entrée d'aperçu (gcTime écoulé sans lecteur), son object URL se révoque.
   `WeakSet` : les QueryClient de test naissent et meurent par centaines. */
const clientsAbonnes = new WeakSet<QueryClient>();
function revoquerALaSortieDuCache(qc: QueryClient) {
  if (clientsAbonnes.has(qc)) return;
  clientsAbonnes.add(qc);
  /* La dernière URL connue de chaque entrée : un aperçu relu (`charger`,
     `staleTime: 0`) remplace son blob, et l'ancien se révoque alors, sans
     attendre la sortie du cache. */
  const derniereUrl = new Map<string, string>();
  qc.getQueryCache().subscribe((evenement) => {
    const { queryKey, queryHash, state } = evenement.query;
    if (queryKey[0] !== CLE_APERCU_PDF) return;
    if (evenement.type === "removed") {
      if (typeof state.data === "string") revoquer(state.data);
      derniereUrl.delete(queryHash);
      return;
    }
    if (evenement.type !== "updated" || typeof state.data !== "string") return;
    const precedente = derniereUrl.get(queryHash);
    if (precedente !== undefined && precedente !== state.data) revoquer(precedente);
    derniereUrl.set(queryHash, state.data);
  });
}

export function ApercuPdfDocument({
  documentId, title = "Aperçu du document", className = "h-full w-full", charger,
}: {
  documentId: string;
  title?: string;
  className?: string;
  /** UN APERÇU QUI N'EST PAS ENCORE UN DOCUMENT : le
   *  rapport d'adéquation ne naît qu'à l'envoi, l'assistant montre d'ici là
   *  celui de l'atelier. `documentId` n'est alors que la clé du cache, et
   *  l'aperçu se relit à chaque ouverture : le rapport reste modifiable. */
  charger?: () => Promise<string>;
}) {
  const qc = useQueryClient();
  useEffect(() => revoquerALaSortieDuCache(qc), [qc]);
  const { data: url, isError } = useQuery({
    queryKey: [CLE_APERCU_PDF, documentId],
    queryFn: charger ?? (() => urlBlobPdfDocument(documentId)),
    staleTime: charger ? 0 : Infinity,
  });
  if (isError) {
    return <p className="p-4 text-sm text-muted-foreground">Aperçu indisponible.</p>;
  }
  if (!url) {
    return <p className="p-4 text-sm text-muted-foreground">Chargement de l'aperçu…</p>;
  }
  return <iframe title={title} src={url} className={className} />;
}
