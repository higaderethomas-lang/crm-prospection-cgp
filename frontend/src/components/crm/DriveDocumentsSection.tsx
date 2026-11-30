/**
 * Le drive du client : TOUS les documents du dossier, en un seul endroit.
 *
 * Les copies de toutes les signatures se rangent dans un même dossier : en
 * cas de contrôle, tous les documents se montrent depuis un seul endroit.
 * Le motif est l'inspection : le jour du contrôle, le CGP ouvre un écran,
 * pas quatre.
 *
 * DEUX DOSSIERS, comme un explorateur de fichiers :
 * - « Pièces du dossier client » : ce que le client a déposé ou que le
 *   CGP a téléversé. C'est `PiecesDossierSection`
 *   entière, avec le dépôt, le retypage, l'analyse et la suppression.
 * - « Réglementation client » : les documents générés
 *   (`document_genere`) de la personne.
 *
 * CE COMPOSANT NE STOCKE RIEN, IL RASSEMBLE. Aucune route nouvelle, aucune
 * table nouvelle : un troisième magasin n'aurait fait qu'ajouter un endroit
 * de plus où douter d'avoir tout vu.
 *
 * CE QUI N'Y ENTRE PAS : les brouillons. Un document non finalisé n'a pas de
 * PDF, il n'y a rien à montrer et rien à télécharger. Le
 * critère est donc `finalise_le` posé, pas une liste de statuts : le jour où
 * un statut s'ajoute au cycle de vie, le drive suit sans être touché.
 */
import { NOM_RAPPORT_PAR_DEFAUT } from "@/lib/nom-rapport";
import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Download } from "lucide-react";
import { DossierDrive } from "@/components/crm/DossierDrive";
import { PiecesDossierSection } from "@/components/crm/PiecesDossierSection";
import { BadgeAMettreAJour } from "@/components/crm/BadgeAMettreAJour";
import type { SectionBilan } from "@/lib/champs-bilan";
import { messageErreur } from "@/lib/erreurs";
import { dateMoyenne } from "@/lib/formats";
import { clesCrm } from "@/hooks/useCrm";
import { listerPieces } from "@/lib/api-base-client";
import {
  LIBELLES_STATUT_DOCUMENT, libellesTypeReglementaire,
  listerDocumentsGeneres, telechargerPdfDocument,
  type DocumentGenere, type TypeDocumentReglementaire,
} from "@/lib/api-reglementaire";
import CompteRendu, { useCompteRendu } from "@/components/commun/CompteRendu";

/* Les familles de documents. Elles se lisent sur la ligne : dans un
   même dossier, un questionnaire signé et un document réglementaire ne se
   distinguent que par là. */
const CATEGORIE_PAR_TYPE: Record<TypeDocumentReglementaire, string> = {
  der: "Document réglementaire",
  lettre_mission: "Document réglementaire",
  rapport_lcb_ft: "Document réglementaire",
  kyc: "Questionnaire",
  questionnaire_esg: "Questionnaire",
  /* « Document réglementaire » : ce badge dit la FAMILLE d'un document,
     pas son nom : le nom est déjà sur la ligne, juste au-dessus, et il suit
     le cabinet : « Rapport de conseil » ou le titre du niveau 2
     et 3. Le document de conseil est un document
     réglementaire comme les autres, il se range avec eux. */
  rapport_adequation: "Document réglementaire",
  /* Le drive porte TOUT ce qui a été produit, y
     compris les types retirés de la liste attendue : un document signé ne
     disparaît pas d'un dossier parce que le métier a changé d'avis. */
  bilan_patrimonial: "Document réglementaire",
  lcb_ft_affaire: "Document réglementaire",
  questionnaire_risque: "Questionnaire",
  /* Le point annuel du contrat : un document réglementaire de
     plein droit, il prouve que le conseil a été revu. */
  suivi_annuel: "Document réglementaire",
  /* Le rapport annuel des arbitrages (migration 0152) : documents déjà en
     base, rangés dans la même famille. */
  rapport_arbitrage_annuel: "Document réglementaire",
  /* Le mandat d'arbitrage lui-même (migration 0152) : même famille. */
  mandat_arbitrage: "Document réglementaire",
  /* La mention de non-conseil d'un retrait (migration 0187). */
  mention_non_conseil: "Document réglementaire",
  /* La convention RTO (cabinets CIF) : même famille. */
  convention_rto: "Document réglementaire",
};

interface LigneDrive {
  cle: string;
  libelle: string;
  categorie: string;
  /** Date qui fait foi pour ce document, celle qui le classe et s'affiche :
   *  sa signature, sinon sa finalisation. */
  date: string;
  statut: string;
  /** Signé avant le dernier changement de statut du cabinet : un signal. */
  aMettreAJour?: boolean;
  telecharger: () => Promise<void>;
}

function ligneDocument(
  document: DocumentGenere, libelles: Record<string, string>,
): LigneDrive {
  return {
    cle: `document-${document.id}`,
    libelle: libelles[document.type],
    categorie: CATEGORIE_PAR_TYPE[document.type],
    date: document.signe_le ?? document.finalise_le ?? document.genere_le,
    statut: LIBELLES_STATUT_DOCUMENT[document.statut],
    aMettreAJour: document.a_mettre_a_jour,
    telecharger: () => telechargerPdfDocument(document.id),
  };
}

/* Ordre TOTAL, du plus récent au plus ancien : `date` départagée par la clé.
   Deux documents signés le même jour feraient des ex aequo, et un tri
   instable ferait danser la liste d'un rendu à l'autre sous les yeux du
   contrôleur. `signe_le` est une date seule et `finalise_le` un instant :
   `Date.parse` ramène les deux au même axe, la journée près. */
function parDateDecroissante(a: LigneDrive, b: LigneDrive): number {
  const ecart = Date.parse(b.date) - Date.parse(a.date);
  return ecart !== 0 ? ecart : a.cle.localeCompare(b.cle);
}

function LignesDocuments({ lignes }: { lignes: LigneDrive[] }) {
  /* LE REFUS SE LIT SUR LA LISTE, pas en toast (aucun Toaster n'est
     monté) : sinon le bouton de téléchargement rendrait la main sans un
     mot, et rien ne distinguerait un fichier absent d'un clic manqué. */
  const { compteRendu, refus } = useCompteRendu();
  const telecharger = async (ligne: LigneDrive) => {
    try {
      await ligne.telecharger();
    } catch (e) {
      refus(e, "Erreur de téléchargement du document.");
    }
  };

  if (lignes.length === 0) {
    return (
      <p className="py-2 text-sm text-muted-foreground">Aucun document.</p>
    );
  }

  return (
    <div className="space-y-2">
      <CompteRendu valeur={compteRendu} />
      {lignes.map((ligne) => (
        <div
          key={ligne.cle}
          className="p-3 rounded-lg border bg-card flex items-center justify-between gap-3"
        >
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium truncate" title={ligne.libelle}>{ligne.libelle}</p>
            <div className="flex items-center gap-2 flex-wrap mt-0.5">
              <span className="marque-badge bg-muted text-muted-foreground text-xs">
                {ligne.categorie}
              </span>
              <span className="text-xs text-muted-foreground">
                {dateMoyenne(ligne.date)}
              </span>
              <span className="text-xs text-muted-foreground">
                · {ligne.statut}
              </span>
              {ligne.aMettreAJour && <BadgeAMettreAJour />}
            </div>
          </div>
          <Button
            size="sm"
            variant="outline"
            className="h-8 gap-1.5 text-xs shrink-0"
            onClick={() => telecharger(ligne)}
          >
            <Download className="h-3.5 w-3.5" />Télécharger
          </Button>
        </div>
      ))}
    </div>
  );
}

export function DriveDocumentsSection({ personneId, allerALaSection }: {
  personneId: string;
  /** Passe-plat vers la section du bilan où les propositions de
   *  la lecture des pièces s'arbitrent. Fourni par la fiche, qui seule sait
   *  changer de section. */
  allerALaSection?: (section: SectionBilan) => void;
}) {
  const libelles = libellesTypeReglementaire(NOM_RAPPORT_PAR_DEFAUT);
  /* Même clé que `PiecesDossierSection` : une seule requête pour les deux,
     le cache la partage. Lue ici pour le compte du dossier entier, le
     chiffre que le CGP oppose au contrôleur. */
  const piecesQ = useQuery({
    queryKey: clesCrm.piecesDossier(personneId),
    queryFn: () => listerPieces(personneId),
  });
  const documentsQ = useQuery({
    queryKey: clesCrm.documentsReglementaires(personneId),
    queryFn: () => listerDocumentsGeneres(personneId),
  });

  /* LA FICHE DE SUIVI ANNUEL NE S'AFFICHE PAS :
     sans gabarit CNCEF le document naît vide, le montrer serait du bruit
     non fonctionnel. Le type reste dans les libellés et l'enum (documents
     déjà signés en base) ; il redeviendra visible avec le gabarit de la
     chambre. */
  const documents = (documentsQ.data?.elements ?? []).filter(
    (d) => d.finalise_le !== null && d.type !== "suivi_annuel",
  );
  const client = documents
    .map((d) => ligneDocument(d, libelles))
    .sort(parDateDecroissante);

  const total = piecesQ.isSuccess && documentsQ.isSuccess
    ? piecesQ.data.elements.length + documents.length
    : null;

  return (
    <Card className="marque-card">
      {/* Pas de titre « Drive » sous l'entrée « Drive » du menu. Le compte
          du dossier, une fois, et seulement s'il n'est pas nul (« 0
          document » au-dessus de dossiers marqués « 0 » ne dirait rien). */}
      {total !== null && total > 0 && (
        <CardHeader className="pb-2">
          <p className="text-right text-xs text-muted-foreground" data-testid="total-drive">
            {total} document{total > 1 ? "s" : ""}
          </p>
        </CardHeader>
      )}
      <CardContent className={`space-y-3${total !== null && total > 0 ? "" : " pt-6"}`}>
        <PiecesDossierSection
          personneId={personneId}
          allerALaSection={allerALaSection}
        />

        {documentsQ.isLoading ? (
          <div className="space-y-2">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        ) : documentsQ.error ? (
          <p className="text-sm text-muted-foreground py-4">
            {messageErreur(documentsQ.error, "Erreur lors du chargement du dossier.")}
          </p>
        ) : (
          <>
            <DossierDrive titre="Réglementation client" nombre={client.length}>
              <LignesDocuments lignes={client} />
            </DossierDrive>
          </>
        )}
      </CardContent>
    </Card>
  );
}
