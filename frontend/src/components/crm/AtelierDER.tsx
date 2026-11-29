/**
 * L'atelier du DER (document d'entrée en relation) : comme le bilan
 * patrimonial, on le crée, le modifie puis le valide (vocabulaire du
 * rapport, jamais « déclaration », `adequation-vocabulaire.test.ts`).
 *
 * PLUS SIMPLE QUE L'ATELIER DU BILAN, ET C'EST VOULU : le DER ne porte
 * AUCUN texte de jugement, contrairement au rapport d'adéquation - c'est
 * un document légal à STRUCTURE FERMÉE (`services/rapports/der.py`), sa
 * matière vient de la fiche du CABINET. NI CARTE DE TITRE NI BLOC
 * OBJECTIFS ICI : l'aperçu et le geste
 * suffisent, comme sur le PDF lui-même.
 *
 * MÊME CYCLE QUE L'ATELIER DU BILAN : Créer (compose le brouillon depuis
 * la fiche telle qu'elle est aujourd'hui), Figer (le PDF officiel, celui
 * qui part en signature). AUCUN ENVOI D'ICI : un seul point de
 * sortie pour les signatures, la Conformité client.
 *
 * FIGER RECOMPOSE D'ABORD (sinon « Figer le DER » rend 422 « aucun texte à rendre » sur un brouillon né avant que le
 * DER soit un type composé, `contenu_html` vide en base). Même remède que
 * le wizard d'enveloppe (`/recomposer`) : un
 * brouillon n'engage rien, on le réécrit depuis la fiche du moment avant
 * de le figer, ce qui répare aussi bien un contenu vide qu'un contenu
 * périmé par une saisie faite entre le Créer et le Figer.
 *
 * LE CYCLE CRÉER/RECOMPOSER/FIGER VIT DANS `useAtelierDocument` : copié
 * dans chaque atelier, il obligerait à corriger deux fois la même règle.
 * Ce qui reste ici est propre au DER : pas de bloc manquant,
 * pas de carte de titre, la garde `cabinetIncomplet`. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApercuPdfDocument } from "@/components/crm/ApercuPdfDocument";
import { ApiError } from "@/lib/api-core";
import { apercuDuDER } from "@/lib/api-der";
import { BoutonGenerer } from "@/components/commun/ActionsCommunes";
import { GestesDocument } from "@/components/crm/GestesDocument";
import { useAtelierDocument } from "@/hooks/useAtelierDocument";
import { messageErreur } from "@/lib/erreurs";
import CompteRendu from "@/components/commun/CompteRendu";
import { useEcritureDossier } from "@/hooks/useMoi";

export interface AtelierDERProps {
  personneId: string;
  /** Revenir au dossier réglementaire (même patron que l'atelier du bilan :
   *  on y entre par la ligne du DER, on en sort par cette flèche). */
  onRetour: () => void;
  /** Le numéro d'enregistrement de la fiche, pour rafraîchir l'aperçu dès
   *  qu'un objectif change (même patron que l'atelier du bilan). */
  versionFiche?: number;
}

type EtatDER =
  | "absent" | "brouillon" | "finalise" | "envoye_signature" | "signe" | "refuse";

/** Ce que l'écran DIT de l'état, et le geste qui vient. Même table que
 *  l'atelier du bilan, mêmes règles (aucun envoi ici). */
const ETAPES: Record<EtatDER, { dit: string; geste?: string; renvoi?: string }> = {
  absent: {
    dit: "Le document n'existe pas encore. Il naîtra du DER tel qu'il est aujourd'hui.",
    geste: "Générer",
  },
  /* UN DER EN BROUILLON EST UN ACCIDENT : « Créer »
     fige dans la foulée (`useAtelierDocument`). On n'y arrive plus que si le
     rendu du PDF a échoué - d'où le geste, qui reprend là où ça s'est
     arrêté. */
  brouillon: {
    /* MÊME MOT QUE LA CRÉATION, partout : le geste EST le même - composer puis figer - et
       « Produire le PDF » aurait fait un second vocabulaire pour un état
       d'exception que le conseiller croise une fois sur cent. */
    dit: "Le PDF n'a pas pu être produit. Relancez : le document est déjà là.",
    geste: "Générer",
  },
  finalise: {
    dit: "Document prêt. Il part avec l'enveloppe Conformité client : le conseiller signe, puis le client.",
    renvoi: "Aller à la Conformité client",
  },
  envoye_signature: { dit: "Envoyé en signature. Le suivi vit dans le dossier réglementaire." },
  signe: { dit: "Signé par le conseiller et le client." },
  refuse: { dit: "Refusé. Le suivi vit dans le dossier réglementaire." },
};

export function AtelierDER({
  personneId, onRetour, versionFiche = 0,
}: AtelierDERProps) {
  /* Générer est une écriture du dossier : sans la capacité,
     l'atelier montre l'aperçu, sans geste. */
  const ecritureDossier = useEcritureDossier();
  const apercu = useQuery({
    queryKey: ["der", "apercu", personneId, versionFiche],
    queryFn: () => apercuDuDER(personneId),
    // Le verdict précédent reste affiché pendant que le suivant se compose
    // (même patron que l'atelier du bilan).
    placeholderData: (precedent) => precedent,
    retry: false,
  });

  /* Le téléchargement du hook n'est plus lu ici : `GestesDocument` porte
     les deux gestes, celui-là et l'ouverture en onglet. */
  const { doc, fige, enCours, avancer, refus } = useAtelierDocument(personneId, "der");
  const etat: EtatDER = !doc ? "absent" : (doc.statut as EtatDER);

  /* LA SEULE GARDE DU DER : la fiche du cabinet, pas celle du
     client. Un DER qui imprimerait « À compléter » à la place du médiateur
     ou de l'ORIAS n'est pas un DER ; le geste qui corrige ça vit ailleurs
     (Mon cabinet), jamais sur cette fiche. */
  const cabinetIncomplet =
    apercu.error instanceof ApiError && apercu.error.code === "cabinet_incomplet";
  /* Le premier manque du document (`details.manquants[].champ`) : le lien
     amène Mon cabinet sur ce champ, pas seulement sur la page. */
  const manquants = cabinetIncomplet
    ? (apercu.error as ApiError).details?.manquants as unknown
    : undefined;
  const premierManque =
    Array.isArray(manquants) && typeof manquants[0]?.champ === "string"
      ? encodeURIComponent(manquants[0].champ)
      : null;

  return (
    <div id="der-document" className="scroll-mt-20 space-y-6">
      {/* CE QUE LE DERNIER GESTE N'A PAS PU FAIRE : recomposer ou figer
          partait en toast, muet, et le bouton
          rendait la main sans un mot. Le hook expose le refus, l'atelier
          l'écrit. */}
      <CompteRendu valeur={refus ? { ton: "refus", phrase: refus } : null} />
      <Button variant="ghost" size="sm" onClick={onRetour} className="-ml-2">
        <ArrowLeft className="h-4 w-4" />
        {/* Le nom de l'onglet d'où l'on vient : le
            DER et le bilan sont des documents de la personne, ils vivent
            donc du côté client. */}
        Retour à la conformité client
      </Button>

      {/* PAS DE CARTE D'ÉTAT : elle ne servait à rien. Son second
          bouton doublait la flèche de retour en haut de page, et l'état
          d'un document qui se crée en un geste tient dans son en-tête.

          Le GESTE survit, monté avec l'ouverture et le téléchargement. */}

      {/* ─── L'APERÇU ─── */}
      <Card className="marque-card">
        {/* LES GESTES EN HAUT À DROITE DU BLOC : ouvrir dans un onglet, télécharger. Ils vivaient
            dans une carte de PLUS sous l'aperçu, qu'il fallait aller
            chercher après avoir fait défiler tout le document. */}
        <CardHeader className="pb-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="typo-card-title">
              {fige ? "Le document" : "Aperçu"}
            </CardTitle>
            <div className="flex flex-wrap items-center gap-2">
              {fige && doc && <GestesDocument documentId={doc.id} titre="le DER" />}
              {/* Pas de geste tant que le cabinet est incomplet : « Créer »
                  rejouerait le même 409, un clic qui ne peut jamais
                  aboutir. */}
              {/* LE CTA PARTAGÉ (`commun/ActionsCommunes`) :
                  « Générer » s'écrit une fois pour toute l'application, et ce
                  qu'il vise passe à l'infobulle. */}
              {ecritureDossier && ETAPES[etat]?.geste && !cabinetIncomplet && (
                <BoutonGenerer
                  precision="le DER"
                  enCours={enCours}
                  onClick={avancer}
                />
              )}
            </div>
          </div>
          {/* PAS DE PHRASE DE DESCRIPTION (aucun sous-titre ni petit texte
              gris purement descriptif). Elle décrivait ce que l'aperçu montre déjà, et
              le titre du bloc dit lequel des deux états on regarde
              (« Aperçu » ou « Le document »). */}
        </CardHeader>
        <CardContent>
          {cabinetIncomplet ? (
            <div className="rounded-md border border-dashed p-6 text-center space-y-3">
              <p className="text-sm text-muted-foreground">
                {messageErreur(apercu.error, "La fiche du cabinet est incomplète.")}
              </p>
              <Button variant="outline" size="sm" asChild>
                <Link to={premierManque ? `/mon-cabinet?champ=${premierManque}` : "/mon-cabinet"}>
                  {premierManque ? "Compléter la fiche du cabinet" : "Aller à Mon cabinet"}
                </Link>
              </Button>
            </div>
          ) : fige ? (
            <ApercuPdfDocument
              documentId={doc!.id}
              title="Aperçu du document figé"
              className="h-[calc(100vh-18rem)] min-h-[32rem] w-full rounded-md border bg-white"
            />
          ) : (
            /* `sandbox=""` : le document ne porte ni script ni lien, et
               rien de ce qu'il porte ne doit pouvoir en sortir (même
               patron que l'atelier du bilan). */
            <iframe
              title="Aperçu du DER"
              sandbox=""
              srcDoc={apercu.data?.contenu_html ?? ""}
              className="h-[calc(100vh-18rem)] min-h-[32rem] w-full rounded-md border bg-white"
            />
          )}
        </CardContent>
      </Card>

      {/* LA CARTE DE PIED EST RETIRÉE (même demande : « les boutons en
          dessous, documents figés par exemple, on s'en fiche, il ne faut pas
          rajouter un bloc en dessous »). Son unique bouton a rejoint
          l'en-tête de l'aperçu, avec l'ouverture en onglet. */}
    </div>
  );
}
