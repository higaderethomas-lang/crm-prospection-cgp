/**
 * LES VERSIONS DU BILAN ENVOYÉES EN SIGNATURE : chacune est
 * conservée, datée et consultable depuis la fiche. La plus ancienne signée est
 * la photo de départ du R1 ; la revue annuelle la compare à la situation du
 * jour. Rien de nouveau n'est stocké : ce sont les documents générés, que le
 * serveur ne supprime pas quand un nouveau bilan est composé.
 */
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, FileText } from "lucide-react";

import { CarteConformite, CLASSE_GESTE_LIEN, LigneConformite } from "@/components/crm/LigneConformite";
import { Button } from "@/components/ui/button";
import { clesCrm } from "@/hooks/useCrm";
import {
  listerDocumentsGeneres, ouvrirPdfDocument, telechargerPdfDocument, type DocumentGenere,
} from "@/lib/api-reglementaire";
import { dateMoyenne } from "@/lib/formats";

const ETATS_ENVOYES = new Set(["envoye_signature", "signe", "refuse"]);

/** La date qui situe la version : sa signature, sinon son figeage, sinon sa création. */
function dateDeLaVersion(d: DocumentGenere): string {
  return d.signe_le ?? d.finalise_le ?? d.genere_le;
}

/** Les bilans partis en signature, du plus récent au plus ancien. */
export function versionsDuBilan(documents: DocumentGenere[]): DocumentGenere[] {
  return documents
    .filter((d) => d.type === "bilan_patrimonial" && ETATS_ENVOYES.has(d.statut))
    .sort((a, b) => dateDeLaVersion(b).localeCompare(dateDeLaVersion(a)));
}

function etat(d: DocumentGenere, plusRecenteSignee: DocumentGenere | undefined): string {
  if (d.statut === "signe") {
    const remplacee = plusRecenteSignee ? ` · remplacée le ${dateMoyenne(plusRecenteSignee.signe_le ?? dateDeLaVersion(plusRecenteSignee))}` : "";
    return `Signé le ${dateMoyenne(d.signe_le ?? d.finalise_le ?? d.genere_le)}${remplacee}`;
  }
  if (d.statut === "refuse") return "Refusé par le client";
  return "En attente de signature";
}

/* LA CARTE DU DESSIN DE LA CONFORMITÉ CLIENT : une ligne par version,
   l'icône du document, sa date, son état, et les deux gestes (l'onglet en
   icône, « Télécharger » en mot). SANS VERSION, PAS DE CARTE : « Aucun
   bilan envoyé en signature » ne dirait rien que la ligne du bilan, juste
   au-dessus, ne dise déjà. */
export function VersionsBilanSignees({ personneId }: { personneId: string }) {
  const documents = useQuery({
    queryKey: clesCrm.documentsReglementaires(personneId),
    queryFn: () => listerDocumentsGeneres(personneId),
  });
  const versions = versionsDuBilan(documents.data?.elements ?? []);
  if (versions.length === 0) return null;

  return (
    <CarteConformite libelle="Versions du bilan envoyées en signature" etiquette="Versions du bilan envoyées en signature" testId="versions-bilan">
      {versions.map((d, rang) => {
        const titre = `Bilan du ${dateMoyenne(dateDeLaVersion(d))}`;
        const plusRecenteSignee = versions.slice(0, rang).filter((v) => v.statut === "signe").at(-1);
        return (
          <LigneConformite
            key={d.id}
            rond={<FileText className="h-5 w-5 shrink-0 text-accent" aria-hidden />}
            titre={titre}
            etat={etat(d, plusRecenteSignee)}
            testId="version-bilan"
            geste={(
              <>
                <Button
                  size="sm" variant="outline" className="h-8 w-8 shrink-0 p-0"
                  title={`Ouvrir ${titre} dans un nouvel onglet`} aria-label={`Ouvrir ${titre}`}
                  onClick={() => void ouvrirPdfDocument(d.id, titre)}
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                </Button>
                <Button
                  size="sm" variant="link" className={CLASSE_GESTE_LIEN} aria-label={`Télécharger ${titre}`}
                  onClick={() => void telechargerPdfDocument(d.id)}
                >
                  Télécharger
                </Button>
              </>
            )}
          />
        );
      })}
    </CarteConformite>
  );
}
