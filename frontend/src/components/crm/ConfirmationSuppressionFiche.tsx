/**
 * LA CONFIRMATION DE SUPPRESSION D'UNE FICHE, qui ne bloque pas le
 * conseiller sans lui dire pourquoi. Une seule fenêtre pour
 * les trois gestes (lead, fiche personne et membre de foyer, fiche
 * société) : elle lit d'abord ce que le serveur ferait
 * (`GET /personnes/{id}/suppression`) et le dit avant le clic.
 *
 * - suppression : la fiche part avec ce qui pendait à elle, compté ;
 * - archivage : la fiche porte des traces opposables (contrôle LCB-FT,
 *   document signé...) ; elle sort des listes, du pipe et de l'agenda, les traces
 *   restent cinq ans (L561-12) ;
 * - refus (correspondance aux gels à lever, dirige une société, porte le
 *   bilan d'un foyer de plus de deux) : dit d'avance, « Supprimer » reste
 *   grisé.
 */
import { useQuery } from "@tanstack/react-query";

import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { apercuSuppression, type ApercuSuppression } from "@/lib/api-base-client";
import { deNom } from "@/lib/noms";

type Libelle = { un: string; plusieurs: string; feminin: boolean };

/** Ce qui part, dans l'ordre où la phrase le dit. */
const SUPPRIMES: Record<string, Libelle> = {
  rendez_vous: { un: "rendez-vous", plusieurs: "rendez-vous", feminin: false },
  opportunites: { un: "opportunité", plusieurs: "opportunités", feminin: true },
  potentiels: { un: "business potentiel", plusieurs: "business potentiels", feminin: false },
  interactions: { un: "interaction", plusieurs: "interactions", feminin: true },
  pieces: { un: "pièce", plusieurs: "pièces", feminin: true },
  questionnaires: { un: "questionnaire", plusieurs: "questionnaires", feminin: false },
  mails_programmes: { un: "mail programmé", plusieurs: "mails programmés", feminin: false },
};

/** Ce qui est conservé : le genre accorde « conservé(e)s ». */
const CONSERVES: Record<string, Libelle> = {
  affaires: { un: "affaire", plusieurs: "affaires", feminin: true },
  propositions: { un: "proposition", plusieurs: "propositions", feminin: true },
  documents: { un: "document réglementaire", plusieurs: "documents réglementaires", feminin: false },
  reservations: { un: "réservation", plusieurs: "réservations", feminin: true },
  pieces_deposees: { un: "pièce déposée", plusieurs: "pièces déposées", feminin: true },
  controles_lcbft: { un: "contrôle LCB-FT", plusieurs: "contrôles LCB-FT", feminin: false },
  criblage: {
    un: "correspondance au registre des gels",
    plusieurs: "correspondances au registre des gels",
    feminin: true,
  },
  societes_archivees: { un: "fiche société archivée", plusieurs: "fiches société archivées", feminin: true },
};

/** Les compteurs non nuls, dans l'ordre du dictionnaire ; une clé inconnue
 *  du front se dit telle quelle plutôt que de disparaître. */
function lignes(compteurs: Record<string, number>, libelles: Record<string, Libelle>) {
  const connues = Object.keys(libelles).filter((cle) => compteurs[cle] > 0);
  const inconnues = Object.keys(compteurs).filter((cle) => !(cle in libelles) && compteurs[cle] > 0);
  return [...connues, ...inconnues].map((cle) => {
    const n = compteurs[cle];
    const libelle = libelles[cle] ?? { un: cle.replace(/_/g, " "), plusieurs: cle.replace(/_/g, " "), feminin: false };
    return { texte: `${n} ${n > 1 ? libelle.plusieurs : libelle.un}`, n, feminin: libelle.feminin };
  });
}

/** « a, b et c » : la liste se lit comme une phrase. */
function enumerer(textes: string[]): string {
  return textes.length < 2 ? textes.join("") : `${textes.slice(0, -1).join(", ")} et ${textes[textes.length - 1]}`;
}

/** Le texte de la confirmation, hors refus (testé seul). */
export function texteSuppression(apercu: ApercuSuppression): string {
  const question = "Êtes-vous sûr de vouloir supprimer cette fiche ?";
  if (apercu.mode === "suppression") {
    const liste = enumerer(lignes(apercu.supprimes, SUPPRIMES).map((l) => l.texte));
    const contenu = liste
      ? `Toutes ses informations seront supprimées : ${liste}.`
      : "Toutes ses informations seront supprimées.";
    return `${question} ${contenu} Cette action est définitive.`;
  }
  const conserves = lignes(apercu.conserves, CONSERVES);
  const seul = conserves.length === 1 && conserves[0].n === 1;
  const feminin = conserves.every((l) => l.feminin);
  const accord = `${feminin ? "e" : ""}${seul ? "" : "s"}`;
  const verbe = seul ? "est" : "sont";
  return `${question} Elle disparaîtra de vos listes, du pipe et de l'agenda. `
    /* Sans « comme la réglementation l'impose » : certaines traces sont
       gardées sans qu'un texte l'exige. */
    + `${enumerer(conserves.map((l) => l.texte))} ${verbe} conservé${accord} 5 ans `
    + `sans être visible${seul ? "" : "s"}.`;
}

export function ConfirmationSuppressionFiche({
  personneId, nom, ouvert, surOuvert, surConfirmer, note, surFermetureFocus,
}: {
  personneId: string;
  /** « Prénom NOM » d'une personne, raison sociale d'une société. */
  nom: string;
  ouvert: boolean;
  surOuvert: (ouvert: boolean) => void;
  surConfirmer: () => void | Promise<void>;
  /** Une phrase propre au contexte (séparation du foyer), sous le texte. */
  note?: string;
  surFermetureFocus?: (evenement: Event) => void;
}) {
  /* Relu à chaque ouverture : entre deux ouvertures, un document a pu être
     signé et la suppression devenir un archivage. */
  const apercuQ = useQuery({
    queryKey: ["apercu-suppression", personneId],
    queryFn: () => apercuSuppression(personneId),
    enabled: ouvert && Boolean(personneId),
    staleTime: 0,
    gcTime: 0,
  });
  const apercu = apercuQ.data;
  const refus = apercu?.refus ?? null;
  const pret = Boolean(apercu) && !refus && !apercuQ.isFetching;
  const texte = apercuQ.isError
    ? "Ce que la suppression emporterait n'a pas pu être lu. Réessayez dans un instant."
    : !apercu || apercuQ.isFetching
      ? "Lecture de ce que la suppression emporterait…"
      : refus
        ? refus.message
        : texteSuppression(apercu);
  return (
    <AlertDialog open={ouvert} onOpenChange={surOuvert}>
      <AlertDialogContent onCloseAutoFocus={surFermetureFocus}>
        <AlertDialogHeader>
          <AlertDialogTitle>Supprimer la fiche {deNom(nom)} ?</AlertDialogTitle>
          <AlertDialogDescription>{texte}</AlertDialogDescription>
          {note && pret && <p className="text-sm text-muted-foreground">{note}</p>}
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Annuler</AlertDialogCancel>
          <AlertDialogAction
            disabled={!pret}
            className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            onClick={() => { void surConfirmer(); }}
          >
            Supprimer
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
