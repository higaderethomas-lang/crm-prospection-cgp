/**
 * Le contenu HTML d'un document réglementaire, lu document par document.
 *
 * La liste d'une fiche ne le porte pas : chaque document composé pèse environ 580
 * Ko (polices en base64), et la Conformité client téléchargerait le HTML de tous
 * les documents du client à chaque ouverture, pour n'en afficher souvent aucun.
 *
 * LA CLÉ PROLONGE CELLE DE LA LISTE : tout geste qui invalide la liste
 * (finaliser, recomposer, éditer) invalide aussi les contenus qui s'y
 * rattachent, par préfixe. Un contenu déjà présent sur le document (réponse
 * d'un geste, fixture) est pris tel quel, sans appel.
 */
import { useQuery } from "@tanstack/react-query";

import { clesCrm } from "@/hooks/useCrm";
import { lireDocumentGenere, type DocumentGenere } from "@/lib/api-reglementaire";

export function useContenuDocument(
  personneId: string,
  doc: DocumentGenere | undefined,
  actif = true,
): string | undefined {
  const aLire = actif && doc !== undefined && doc.contenu_html == null;
  const requete = useQuery({
    queryKey: [...clesCrm.documentsReglementaires(personneId), "contenu", doc?.id],
    queryFn: () => lireDocumentGenere(doc!.id),
    enabled: aLire,
  });
  if (!doc) return undefined;
  return doc.contenu_html ?? requete.data?.contenu_html ?? undefined;
}
